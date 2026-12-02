package app.hotshot.chat;

import android.Manifest;
import android.annotation.SuppressLint;
import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothManager;
import android.bluetooth.BluetoothServerSocket;
import android.bluetooth.BluetoothSocket;
import android.content.Context;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.SystemClock;

import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.Closeable;
import java.io.DataInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.net.URLDecoder;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * The backup path to the computer, for when the phone cannot reach it by itself.
 *
 * A VPN captures this app's outgoing connections, the local network included, but leaves incoming ones alone. So the
 * computer dials the phone (TCP 47802 over Wi-Fi or the hotspot, or Bluetooth RFCOMM) and the app sends its HTTPS
 * connections through that link, by way of a port on 127.0.0.1. TLS still runs end to end with the pinned
 * certificate; this class only carries bytes. The protocol matches desktop/tunnel.py.
 */
final class Tunnel {
    interface Listener {
        void onLink(boolean up, String name);
    }

    static final int PORT = 47802;
    static final UUID BT_UUID = UUID.fromString("c9a1f3b2-6e4d-4f7a-8b25-0d3e9f61a7c4");
    private static final int OPEN = 1, DATA = 2, CLOSE = 3, ACK = 4, PING = 5;
    private static final int CHUNK = 16384, WINDOW = 512 * 1024;
    private static final byte[] END = new byte[0];

    private final Context ctx;
    private final Prefs prefs;
    private final Listener listener;
    private final AtomicInteger ids = new AtomicInteger(1);
    private volatile boolean running;
    private volatile ServerSocket tcp;
    private volatile ServerSocket local;
    private volatile BluetoothServerSocket bt;
    private volatile Link link;

    Tunnel(Context ctx, Prefs prefs, Listener listener) {
        this.ctx = ctx.getApplicationContext();
        this.prefs = prefs;
        this.listener = listener;
    }

    /** The port on 127.0.0.1 that leads to the computer while a link is up. */
    int port() {
        ServerSocket l = local;
        return l == null ? 0 : l.getLocalPort();
    }

    boolean up() {
        Link l = link;
        return l != null && l.alive;
    }

    /** True for a link over Wi-Fi or the hotspot, false for the much slower Bluetooth. */
    boolean wifi() {
        Link l = link;
        return l != null && l.alive && l.tcp;
    }

    void start() {
        if (running) {
            return;
        }
        running = true;
        try {
            local = new ServerSocket(0, 50, InetAddress.getByName("127.0.0.1"));
        } catch (IOException e) {
            running = false;
            return;
        }
        thread(this::acceptLocal, "tunnel-local");
        thread(this::acceptTcp, "tunnel-tcp");
        thread(this::acceptBluetooth, "tunnel-bt");
        thread(this::keepAlive, "tunnel-ping");
    }

    void stop() {
        running = false;
        quietly(local);
        quietly(tcp);
        quietly(bt);
        Link l = link;
        if (l != null) {
            l.close();
        }
    }

    private static void thread(Runnable r, String name) {
        Thread t = new Thread(r, name);
        t.setDaemon(true);
        t.start();
    }

    private static void quietly(Closeable c) {
        if (c != null) {
            try {
                c.close();
            } catch (IOException ignored) {
                // already closed
            }
        }
    }

    private static void pause(long ms) {
        try {
            Thread.sleep(ms);
        } catch (InterruptedException ignored) {
            Thread.currentThread().interrupt();
        }
    }

    // ── the app's own connections
    private void acceptLocal() {
        while (running) {
            try {
                Socket s = local.accept();
                Link l = link;
                if (l != null && l.alive) {
                    s.setTcpNoDelay(true);
                    l.open(s);
                } else {
                    s.close();
                }
            } catch (IOException e) {
                if (!running) {
                    return;
                }
                pause(500);
            }
        }
    }

    // ── the computer's calls
    private void acceptTcp() {
        while (running) {
            try {
                ServerSocket s = new ServerSocket();
                s.setReuseAddress(true);
                s.bind(new InetSocketAddress(PORT));
                tcp = s;
                while (running) {
                    final Socket c = s.accept();
                    c.setTcpNoDelay(true);
                    c.setKeepAlive(true);
                    thread(() -> {
                        try {
                            take(c.getInputStream(), c.getOutputStream(), c, true);
                        } catch (IOException e) {
                            quietly(c);
                        }
                    }, "tunnel-link");
                }
            } catch (IOException e) {
                quietly(tcp);
                tcp = null;
                if (running) {
                    pause(5000);    // the port is taken for now; try again
                }
            }
        }
    }

    private boolean mayUseBluetooth() {
        return Build.VERSION.SDK_INT < 31
                || ctx.checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT) == PackageManager.PERMISSION_GRANTED;
    }

    @SuppressLint("MissingPermission")
    private void acceptBluetooth() {
        while (running) {
            BluetoothManager bm = (BluetoothManager) ctx.getSystemService(Context.BLUETOOTH_SERVICE);
            BluetoothAdapter adapter = bm == null ? null : bm.getAdapter();
            if (adapter == null) {
                return;     // no Bluetooth on this phone
            }
            if (!mayUseBluetooth() || !adapter.isEnabled()) {
                pause(5000);
                continue;
            }
            try {
                BluetoothServerSocket s = adapter.listenUsingRfcommWithServiceRecord("HotShot", BT_UUID);
                bt = s;
                while (running) {
                    final BluetoothSocket c = s.accept();
                    thread(() -> {
                        try {
                            take(c.getInputStream(), c.getOutputStream(), c, false);
                        } catch (IOException e) {
                            quietly(c);
                        }
                    }, "tunnel-link");
                }
            } catch (IOException | SecurityException e) {
                quietly(bt);
                bt = null;
                if (running) {
                    pause(3000);    // Bluetooth was turned off; listen again once it is back
                }
            }
        }
    }

    /** "HOTSHOT1 <certificate sha256> <name>": only the paired computer is taken, or any one while not paired. */
    private void take(InputStream rawIn, OutputStream rawOut, Closeable c, boolean tcpLink) {
        try {
            if (c instanceof Socket) {
                ((Socket) c).setSoTimeout(8000);
            }
            StringBuilder line = new StringBuilder();
            int b;
            while ((b = rawIn.read()) != -1 && b != '\n' && line.length() < 512) {
                line.append((char) b);
            }
            String[] parts = line.toString().trim().split(" ");
            String pin = prefs.pin();
            boolean ours = parts.length >= 2 && "HOTSHOT1".equals(parts[0]) && (pin == null || pin.equals(parts[1]));
            Link old = link;
            boolean busy = old != null && old.alive && old.tcp && !tcpLink;     // Wi-Fi is far faster: keep it
            if (!ours || busy) {
                rawOut.write("NO\n".getBytes(StandardCharsets.US_ASCII));
                rawOut.flush();
                quietly(c);
                return;
            }
            rawOut.write("OK\n".getBytes(StandardCharsets.US_ASCII));
            rawOut.flush();
            if (c instanceof Socket) {
                ((Socket) c).setSoTimeout(0);
            }
            String name = parts.length >= 3 ? URLDecoder.decode(parts[2], "UTF-8") : "";
            Link l = new Link(rawIn, rawOut, c, tcpLink);
            link = l;
            if (old != null) {
                old.close();
            }
            listener.onLink(true, name);
            l.run();
            if (link == l) {
                link = null;
                listener.onLink(false, name);
            }
        } catch (IOException | RuntimeException e) {
            quietly(c);
        }
    }

    private void keepAlive() {
        while (running) {
            pause(10000);
            Link l = link;
            if (l != null && l.alive) {
                if (SystemClock.elapsedRealtime() - l.seen > 35000) {
                    l.close();
                } else {
                    l.send(PING, 0, null, 0, 0);
                }
            }
        }
    }

    private final class Link {
        final DataInputStream in;
        final OutputStream out;
        final Closeable carrier;
        final boolean tcp;
        final Map<Integer, Stream> streams = new ConcurrentHashMap<>();
        final byte[] head = new byte[9];
        volatile boolean alive = true;
        volatile long seen = SystemClock.elapsedRealtime();

        Link(InputStream in, OutputStream out, Closeable carrier, boolean tcp) {
            this.in = new DataInputStream(new BufferedInputStream(in, 65536));
            this.out = new BufferedOutputStream(out, 65536);
            this.carrier = carrier;
            this.tcp = tcp;
        }

        synchronized void send(int type, int sid, byte[] b, int off, int len) {
            if (!alive) {
                return;
            }
            try {
                ByteBuffer.wrap(head).put((byte) type).putInt(sid).putInt(len);
                out.write(head);
                if (len > 0) {
                    out.write(b, off, len);
                }
                out.flush();
            } catch (IOException e) {
                close();
            }
        }

        void open(Socket s) {
            Stream st = new Stream(this, ids.getAndAdd(2), s);
            streams.put(st.id, st);
            send(OPEN, st.id, null, 0, 0);
            st.start();
        }

        void run() {
            byte[] h = new byte[9];
            try {
                while (alive) {
                    in.readFully(h);
                    ByteBuffer bb = ByteBuffer.wrap(h);
                    int type = bb.get() & 0xff;
                    int sid = bb.getInt();
                    int len = bb.getInt();
                    if (len < 0 || len > (1 << 20)) {
                        break;
                    }
                    byte[] p = new byte[len];
                    in.readFully(p);
                    seen = SystemClock.elapsedRealtime();
                    Stream st = streams.get(sid);
                    if (type == DATA && st != null) {
                        st.inbox.add(p);
                    } else if (type == ACK && st != null && len == 4) {
                        st.credit(ByteBuffer.wrap(p).getInt());
                    } else if (type == CLOSE) {
                        st = streams.remove(sid);
                        if (st != null) {
                            st.inbox.add(END);
                        }
                    } else if (type == OPEN) {
                        send(CLOSE, sid, null, 0, 0);     // only the phone opens streams
                    }
                }
            } catch (IOException ignored) {
                // the computer went away
            }
            close();
        }

        void close() {
            if (!alive) {
                return;
            }
            alive = false;
            quietly(carrier);
            for (Stream st : streams.values()) {
                st.inbox.add(END);
                st.credit(0);
            }
            streams.clear();
        }
    }

    private static final class Stream {
        final Link link;
        final int id;
        final Socket sock;
        final LinkedBlockingQueue<byte[]> inbox = new LinkedBlockingQueue<>();
        private int credit = WINDOW;
        private volatile boolean done;

        Stream(Link link, int id, Socket sock) {
            this.link = link;
            this.id = id;
            this.sock = sock;
        }

        void start() {
            thread(this::pumpOut, "tunnel-out");
            thread(this::pumpIn, "tunnel-in");
        }

        synchronized void credit(int n) {
            credit += n;
            notifyAll();
        }

        /** The app's bytes to the computer, never more than the window the computer has room for. */
        private void pumpOut() {
            byte[] buf = new byte[CHUNK];
            try {
                InputStream in = sock.getInputStream();
                int n;
                while ((n = in.read(buf)) > 0) {
                    synchronized (this) {
                        while (credit < n && link.alive && !done) {
                            wait(1000);
                        }
                        if (!link.alive || done) {
                            break;
                        }
                        credit -= n;
                    }
                    link.send(DATA, id, buf, 0, n);
                }
            } catch (IOException | InterruptedException ignored) {
                // the app closed the connection, or the link went down
            }
            ended();
        }

        /** The computer's bytes to the app; what is queued is written before the socket closes. */
        private void pumpIn() {
            byte[] ack = new byte[4];
            try {
                OutputStream out = sock.getOutputStream();
                while (true) {
                    byte[] b = inbox.take();
                    if (b == END) {
                        break;
                    }
                    out.write(b);
                    out.flush();
                    ByteBuffer.wrap(ack).putInt(b.length);
                    link.send(ACK, id, ack, 0, 4);
                }
            } catch (IOException | InterruptedException ignored) {
                // the app stopped reading
            }
            ended();
            done = true;
            credit(0);
            quietly(sock);
        }

        private void ended() {
            if (link.streams.remove(id) != null) {
                link.send(CLOSE, id, null, 0, 0);
            }
            inbox.add(END);
        }
    }
}
