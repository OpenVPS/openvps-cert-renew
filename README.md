# openvps-cert-renew

أداة صغيرة تجدّد شهادات TLS قبل ما تنتهي، وبعدها تعمل reload للخدمة. بتقرا ملف JSON فيه الشهادات وأمر التجديد وأمر الـ reload، وبتشتغل من cron. بايثون 3 بدون مكتبات (بتستخدم أمر `openssl` الموجود في النظام).

Renews TLS certificates before they expire, then reloads the service that serves them. One JSON config holds the certificates, the renewal command and the reload command. Pure Python 3, no dependencies (it reads expiry with the `openssl` binary).

## التثبيت / Install

```bash
git clone https://github.com/OpenVPS/openvps-cert-renew.git
cd openvps-cert-renew
```

## الإعداد / Config

اعمل ملف `certs.json`:

```json
{
  "renew_command": "certbot renew --quiet",
  "reload_command": "systemctl reload nginx",
  "certs": [
    {"domain": "example.com", "path": "/etc/letsencrypt/live/example.com/fullchain.pem"},
    {"domain": "api.example.com", "path": "/etc/letsencrypt/live/api.example.com/fullchain.pem"}
  ]
}
```

- `renew_command`: الأمر اللي بيجدّد الشهادات، زي `certbot renew` / the renewal command.
- `reload_command`: بيتنفذ بعد التجديد بس، عشان الخدمة تقرا الشهادة الجديدة / runs only after a renewal.
- `certs`: كل شهادة باسمها ومسار ملف الـ fullchain / each certificate with its domain and fullchain path.

## الاستخدام / Usage

```bash
# شوف إيه اللي قرب ينتهي من غير ما تغيّر حاجة
python3 cert_renew.py --config certs.json --dry-run

# جدّد فعليًا واعمل reload
python3 cert_renew.py --config certs.json

# عايز تجدد بدري أكتر (قبل 30 يوم مثلًا)
python3 cert_renew.py --config certs.json --days 30
```

- `--days`: يجدّد لو باقي أقل من كذا يوم (الافتراضي 21) / renew below this many days, default 21.
- `--dry-run`: يعرض الحالة بس، من غير تجديد ولا reload / report only.
- `--json`: يطبع النتيجة JSON / print JSON.

المخرجات / Output:

```
cert-renew: 2 certificate(s), renew below 21 days
OK     example.com                    64.3 days left  /etc/letsencrypt/live/example.com/fullchain.pem
DUE    api.example.com                12.1 days left  /etc/letsencrypt/live/api.example.com/fullchain.pem
RENEW  certbot renew --quiet
RELOAD systemctl reload nginx
RESULT  OK
```

الأداة مش بتفترض إن التجديد نجح: بعد ما تشغّل `renew_command` بتقرا الشهادات تاني، ولو لسه قربت تنتهي أو فيه شهادة مش مقروءة بترجع كود خروج 1 وما بتعملش reload.

It does not assume renewal worked: after `renew_command` it reads every certificate again, and if one is still close to expiry or unreadable it exits 1 and skips the reload.

أكواد الخروج / Exit codes:

- `0`: كل حاجة تمام، أو التجديد نجح والـ reload اشتغل / all good.
- `1`: شهادة قربت تنتهي بعد التجديد، أو ملف مش مقروء، أو أمر فشل / a problem.
- `2`: الإعداد أو الوسائط غلط / bad config or arguments.

## كل يوم بـ cron / Daily cron

```bash
17 3 * * * python3 /opt/openvps-cert-renew/cert_renew.py --config /opt/openvps-cert-renew/certs.json >> /var/log/cert-renew.log 2>&1
```

## ملحوظة / Note

الأداة بتشغّل أوامر شل من ملف الإعداد، فخلي الملف مقروء للمستخدم اللي بيشغّل الـ cron بس.

The tool runs shell commands from the config file, so keep that file readable only by the user who runs it.

## الترخيص / License

MIT
