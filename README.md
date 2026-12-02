<div align="center">

<img src=".github/assets/logo.png" width="170" alt="HotShot logo">

# HotShot

**Fire your files. No internet needed.**

**فایل‌هات رو شلیک کن. اینترنت لازم نیست.**

A Telegram-style chat for moving files between your Android phone and Windows PC, over a shared Wi-Fi, your phone's hotspot or Bluetooth, with no internet.

[![Download](https://img.shields.io/badge/Download-APK%20%26%20Setup-0b74ec?style=for-the-badge)](https://github.com/Mohammad13854224/HotShot/releases/latest)
[![Build](https://img.shields.io/github/actions/workflow/status/Mohammad13854224/HotShot/build.yml?style=for-the-badge&label=build)](https://github.com/Mohammad13854224/HotShot/actions)

[فارسی](#فارسی) · [English](#english)

</div>

<div dir="rtl">

## فارسی

### چرا HotShot؟

- **بدون اینترنت:** اینترنت گوشی را خاموش کن. یک وای‌فای مشترک، هات‌اسپات گوشی یا بلوتوث کافی است و هیچ داده‌ای از دستگاه‌های خودت بیرون نمی‌رود.
- **با VPN هم کار می‌کند:** اگر VPN گوشی جلوی اتصال را بگیرد، کامپیوتر خودش به گوشی زنگ می‌زند و ارتباط از همان راه برقرار می‌شود.
- **چند گفتگوی جدا:** هر گفتگو نام خودش و پوشه‌ی ذخیره‌ی خودش را روی هر دو دستگاه دارد و تا پوشه را انتخاب نکنی باز نمی‌شود. تاریخچه‌ی هر گفتگو هم در فایل `HotShot-chat.json` داخل همان پوشه ذخیره می‌شود.
- **دریافت به انتخاب خودت:** برای هر گفتگو جدا تعیین کن گوشی و کامپیوتر فایل‌ها را خودکار بگیرند یا با زدن دکمه‌ی دانلود.
- **همگام و زنده:** هر پیام یا تغییری همان لحظه روی دستگاه دیگر دیده می‌شود و برنامه فقط وقتی چیزی تغییر کند به‌روز می‌شود.
- **بدون سقف سرعت:** فایل‌ها خام و مستقیم در پوشه‌ی گفتگو نوشته می‌شوند. سرعت را وای‌فای گوشی تعیین می‌کند، نه برنامه.
- **امن:** همه‌ی ارتباط‌ها با TLS رمز می‌شوند. گوشی فقط با کد یک‌بارمصرف جفت می‌شود و بعد از آن فقط به گواهی همان کامپیوتر اعتماد می‌کند.
- **ادامه بعد از قطعی:** اگر ارتباط قطع شود، انتقال از همان‌جا ادامه پیدا می‌کند.
- **دو زبان و دو تم:** فارسی راست‌به‌چپ و انگلیسی چپ‌به‌راست، با تم روز و شب.

### نصب

از [صفحه‌ی دانلود](https://github.com/Mohammad13854224/HotShot/releases/latest) این دو فایل را بگیر:

- `HotShot-Setup.exe` روی کامپیوتر: برنامه را نصب می‌کند، میانبر می‌سازد و اجازه‌ی فایروال را هم خودش می‌گیرد. داده‌ها در `%LOCALAPPDATA%\HotShot` می‌مانند.
- `HotShot.apk` روی گوشی: نسخه‌های بعدی روی همین نسخه نصب می‌شوند و داده‌ها می‌مانند.

### شروع

1. گوشی و کامپیوتر را به هم برسان، به یکی از این سه راه:
   - هر دو به یک وای‌فای وصل باشند؛
   - کامپیوتر به هات‌اسپات گوشی وصل باشد؛
   - یا گوشی و کامپیوتر یک‌بار در تنظیمات بلوتوث ویندوز با هم جفت شده باشند و بلوتوث هر دو روشن باشد.
2. HotShot را روی کامپیوتر باز کن.
3. از منوی برنامه «اتصال گوشی» را بزن.
4. اپ گوشی را باز کن و کد ۸ رقمی را وارد کن. این کار فقط یک‌بار لازم است.

برای بیشترین سرعت، باند هات‌اسپات یا وای‌فای را روی **5GHz** بگذار و دو دستگاه را نزدیک هم نگه دار. بلوتوث خیلی کندتر است (حدود ۱۰۰ تا ۲۰۰ کیلوبایت بر ثانیه) و برای پیام و فایل‌های کوچک مناسب است؛ اگر بعداً وای‌فای در دسترس باشد، گوشی خودش به آن جابه‌جا می‌شود.

بعضی مودم‌ها در شبکه‌ی مهمان دستگاه‌ها را از هم جدا می‌کنند (AP isolation)؛ در آن حالت از شبکه‌ی اصلی، هات‌اسپات یا بلوتوث استفاده کن. اگر VPN کامپیوتر «Kill switch» یا مسدود کردن شبکه‌ی محلی دارد، دسترسی به شبکه‌ی محلی (LAN) را در تنظیماتش آزاد کن.

اندروید اجازه نمی‌دهد خود ریشه‌ی حافظه یا پوشه‌ی Download را انتخاب کنی. در پنجره‌ی انتخاب پوشه یک زیرپوشه بساز.

### چرا فایل‌ها فشرده نمی‌شوند؟

عکس، ویدیو، APK و ZIP از قبل فشرده‌اند و حجمشان کم نمی‌شود. فشرده‌سازی چنین داده‌ای روی لپ‌تاپ آزمایشی حدود ۲۴ مگابایت بر ثانیه بود، پس معمولاً انتقال را کندتر می‌کند.

</div>

## English

### Why HotShot?

- **No internet:** turn mobile data off. A shared Wi-Fi, the phone's hotspot or Bluetooth is enough, and nothing leaves your own devices.
- **Works with a VPN:** if a VPN on the phone blocks the way to the PC, the PC dials the phone instead and the connection runs through that.
- **Separate chats:** each chat has its own name and its own save folder on both devices, and stays closed until a folder is chosen. Its history is also saved as `HotShot-chat.json` in that folder.
- **Receive on your terms:** per chat, choose whether the phone and the PC take files automatically or wait for you to press download.
- **Live sync:** messages and changes show up on the other device at once, and nothing refreshes unless something changed.
- **No speed cap:** files go raw, straight into the chat's folder. Your Wi-Fi sets the speed, not the app.
- **Secure:** everything is encrypted with TLS. The phone pairs once with a one-time code and then trusts only that computer's certificate.
- **Resumes:** a dropped connection picks up where it stopped.
- **Two languages, two themes:** Persian right-to-left and English left-to-right, with day and night themes.

### Install

Get both files from the [latest release](https://github.com/Mohammad13854224/HotShot/releases/latest):

- `HotShot-Setup.exe` for the PC: installs the program, adds shortcuts and sets up the firewall rule. Data lives in `%LOCALAPPDATA%\HotShot`.
- `HotShot.apk` for the phone: later versions install over it and keep your data.

### Getting started

1. Bring the phone and the PC together in one of three ways:
   - both on the same Wi-Fi;
   - the PC on the phone's hotspot;
   - or the phone paired once with the PC in Windows Bluetooth settings, with Bluetooth on for both.
2. Open HotShot on the PC.
3. Choose **Connect phone** from the menu.
4. Open the phone app and enter the 8-digit code. You only do this once.

For the best speed, set the hotspot or Wi-Fi band to **5GHz** and keep the devices close. Bluetooth is much slower (about 100 to 200 KB/s) and suits messages and small files; when Wi-Fi becomes available, the phone moves over to it by itself.

Some routers keep devices on a guest network apart (AP isolation); use the main network, the hotspot or Bluetooth instead. If a VPN on the PC has a kill switch or blocks the local network, allow LAN access in its settings.

Android does not let apps pick the storage root or the Download folder itself, so create a subfolder in the folder picker.

## Build

Every push to `main` runs the server tests and builds `HotShot-Setup.exe` and `HotShot.apk` in GitHub Actions. A tag like `v1.0.0` publishes both as a release.

To sign the APK with a fixed key, add two repository secrets: `SIGNING_KEY` (the key file in base64) and `SIGNING_PASSWORD`. The key never enters the repository.

The [Vazirmatn](https://github.com/rastikerdar/vazirmatn) font is used under the SIL Open Font License. Emoji on the PC come from [Twemoji](https://github.com/jdecked/twemoji) (graphics CC BY 4.0) through the [twemoji-colr-font](https://www.npmjs.com/package/twemoji-colr-font) package; its licence is in `desktop/web/fonts/TWEMOJI-LICENSE.txt`.

Run from source:

```bash
pip install -r desktop/requirements.txt
python desktop/hotshot.py
python tests/test_server.py
```
