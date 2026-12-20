# deploy/secrets/

Files the server reads at run time that are secrets in themselves. Everything in this folder except this README is
gitignored. On the VPS this folder is mounted read-only into the server container at `/run/hey-secrets/`.

| File (any name) | `.env` line | Where it comes from |
|---|---|---|
| `AuthKey_<KEYID>.p8` | `APNS_KEY_PATH=/run/hey-secrets/AuthKey_<KEYID>.p8` | Apple developer portal → Keys (docs/DEPLOY.md, "The APNs key") |
| `fcm-service-account.json` | `FCM_CREDENTIALS_PATH=/run/hey-secrets/fcm-service-account.json` | Firebase console → Project settings → Service accounts |
| `uidai-certificate.cer` | `AADHAAR_CERT_PATH=/run/hey-secrets/uidai-certificate.cer` | UIDAI's official website (optional) |

Copy them up with `scp`, then make them readable by the container's user (uid 10001) and nobody else:

```bash
sudo chown 10001:10001 /opt/hey/deploy/secrets/*
sudo chmod 400 /opt/hey/deploy/secrets/*
```

Keep a copy of each somewhere safe off the server; the `.p8` can be downloaded from Apple only once.
