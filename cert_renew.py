#!/usr/bin/env python3
"""openvps-cert-renew: renew TLS certificates before they expire, then reload the service.

Pure Python 3, no dependencies. It reads certificate expiry with the openssl
binary that ships with the OS.

Usage: python3 cert_renew.py --config certs.json [--days 21] [--dry-run] [--json]

Config file (JSON):

{
  "renew_command": "certbot renew --quiet",
  "reload_command": "systemctl reload nginx",
  "certs": [
    {"domain": "example.com", "path": "/etc/letsencrypt/live/example.com/fullchain.pem"}
  ]
}

Every certificate older than --days (default 21) makes the tool run
renew_command, check that the expiry actually moved, then run reload_command.
Exit code 0 means nothing was due or everything renewed, 1 means something
failed, 2 means the config or arguments were unusable.
"""
import argparse
import calendar
import json
import subprocess
import sys
import time


def read_not_after(path):
    """Return the certificate's notAfter as an epoch timestamp."""
    try:
        run = subprocess.run(
            ["openssl", "x509", "-enddate", "-noout", "-in", path],
            capture_output=True, text=True, timeout=30,
        )
    except OSError as e:
        raise RuntimeError("could not run openssl: %s" % e)
    except subprocess.SubprocessError as e:
        raise RuntimeError("openssl timed out or failed: %s" % e)
    if run.returncode != 0:
        detail = (run.stderr or "").strip().splitlines()
        raise RuntimeError(detail[-1] if detail else "openssl could not read the file")
    text = run.stdout.strip()
    if "=" not in text:
        raise RuntimeError("unexpected openssl output: %r" % text[:80])
    value = text.split("=", 1)[1].strip().replace("GMT", "").strip()
    try:
        stamp = time.strptime(value, "%b %d %H:%M:%S %Y")
    except ValueError:
        raise RuntimeError("could not parse notAfter: %r" % value)
    return calendar.timegm(stamp)


def days_left(stamp):
    return (stamp - time.time()) / 86400.0


def run_command(command, label):
    """Run a shell command, return (ok, output)."""
    try:
        run = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=600)
    except subprocess.SubprocessError as e:
        return False, "%s failed: %s" % (label, e)
    output = ((run.stdout or "") + (run.stderr or "")).strip()
    return run.returncode == 0, output


def survey(certs):
    results = []
    for item in certs:
        domain = item.get("domain") or item.get("path") or "?"
        path = item.get("path", "")
        entry = {"domain": domain, "path": path, "ok": False, "days": None, "error": None}
        if not path:
            entry["error"] = "no path in config"
        elif not path.startswith("/") and not path.lower().endswith((".pem", ".crt", ".cer")):
            entry["error"] = "not a certificate path"
        else:
            try:
                entry["days"] = days_left(read_not_after(path))
                entry["ok"] = True
            except RuntimeError as e:
                entry["error"] = str(e)
        results.append(entry)
    return results


def main():
    ap = argparse.ArgumentParser(description="Renew TLS certificates that are close to expiry")
    ap.add_argument("--config", required=True, help="JSON config with renew_command, reload_command and certs")
    ap.add_argument("--days", type=float, default=21.0, help="renew when fewer days than this are left, default 21")
    ap.add_argument("--dry-run", action="store_true", help="report what is due, change nothing")
    ap.add_argument("--json", action="store_true", help="print JSON instead of text")
    a = ap.parse_args()

    try:
        with open(a.config, "r", encoding="utf-8") as f:
            config = json.load(f)
    except OSError as e:
        print("cannot read config %s: %s" % (a.config, e))
        return 2
    except ValueError as e:
        print("config %s is not valid JSON: %s" % (a.config, e))
        return 2

    certs = config.get("certs")
    if not isinstance(certs, list) or not certs:
        print("config %s needs a non-empty \"certs\" list" % a.config)
        return 2
    renew_command = config.get("renew_command")
    reload_command = config.get("reload_command")

    results = survey(certs)
    errors = [r for r in results if not r["ok"]]
    due = [r for r in results if r["ok"] and r["days"] <= a.days]

    report = {
        "config": a.config,
        "threshold_days": a.days,
        "dry_run": a.dry_run,
        "certs": results,
        "due": [r["domain"] for r in due],
        "errors": [r["domain"] for r in errors],
        "actions": [],
        "ok": False,
    }

    if not a.dry_run and due:
        if not renew_command:
            report["actions"].append({"action": "renew", "ok": False,
                                      "detail": "no renew_command in config"})
        else:
            ok, output = run_command(renew_command, "renew_command")
            report["actions"].append({"action": "renew", "command": renew_command,
                                      "ok": ok, "detail": output[-400:]})
        # Re-read the certificates: renewal that did not move the expiry is a failure.
        after = survey(certs)
        report["certs"] = after
        still_due = [r for r in after if r["ok"] and r["days"] <= a.days]
        report["due"] = [r["domain"] for r in still_due]
        errors = [r for r in after if not r["ok"]]
        report["errors"] = [r["domain"] for r in errors]
        if reload_command and not still_due and not errors:
            ok, output = run_command(reload_command, "reload_command")
            report["actions"].append({"action": "reload", "command": reload_command,
                                      "ok": ok, "detail": output[-400:]})

    report["ok"] = not report["due"] and not report["errors"] and all(
        act["ok"] for act in report["actions"])

    if a.json:
        print(json.dumps(report, indent=2))
    else:
        print("cert-renew: %d certificate(s), renew below %.0f days%s"
              % (len(report["certs"]), a.days, " (dry run)" if a.dry_run else ""))
        for r in report["certs"]:
            if r["ok"]:
                state = "DUE" if r["days"] <= a.days else "OK"
                print("%-6s %-28s %6.1f days left  %s" % (state, r["domain"], r["days"], r["path"]))
            else:
                print("%-6s %-28s %s" % ("ERROR", r["domain"], r["error"]))
        for act in report["actions"]:
            print("%-6s %s%s" % ("RENEW" if act["action"] == "renew" else "RELOAD",
                                 act.get("command", ""), "" if act["ok"] else "  -> failed"))
            if not act["ok"] and act.get("detail"):
                print("       %s" % act["detail"].replace("\n", "\n       "))
        print("RESULT  %s" % ("OK" if report["ok"] else "PROBLEM"))

    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
