# Diya backup and restore

The backup covers MongoDB's configured Diya database and all local storage
roots: `data/`, plus any `BRAIN_RAW_DIR` or `BRAIN_INDEX_PATH` configured outside
that directory. `.env` and application code are deliberately excluded. Keep
`.env` and any integration credentials in a separate password vault.

Backups contain conversations, documents, and personal memory. Store them on an
encrypted, access-controlled drive (for example, a BitLocker-protected external
drive). The destination directory must already exist and must be outside the
project and Diya data folders.

The backup files are not individually encrypted. For Windows 10 Home, use
Windows Device Encryption to protect both Diya's live data and backups stored
on `C:`. Sign in with an administrator account, open **Settings → Update &
Security → Device encryption**, and enable it if Windows offers the option.
Confirm the recovery key is available from the Microsoft/work account or in a
separate secure location before relying on the encrypted drive. Do not save the
only recovery key in Downloads or on the same drive. Device Encryption is
available on Windows Home only on supported hardware; if the option is absent,
check **System Information → Device Encryption Support** as administrator.
See [Microsoft's Device Encryption guide](https://support.microsoft.com/en-us/windows/security/encryption/device-encryption-in-windows).

## Create and verify a backup

1. Close Diya so the API is stopped. Leave the `diya-mongodb` Docker container
   running.
2. Open PowerShell in the project folder and choose an existing backup folder:

   ```powershell
   .\.venv\Scripts\python.exe .\scripts\backup_diya.py backup --destination "E:\DiyaBackups"
   ```

3. Verify the created backup before relying on it:

   ```powershell
   .\.venv\Scripts\python.exe .\scripts\backup_diya.py verify "E:\DiyaBackups\diya-YYYYMMDDTHHMMSSZ"
   ```

The command writes a versioned manifest with SHA-256 hashes for each local file
and the compressed MongoDB dump. It publishes the backup directory only after
the copied files pass verification. Keep more than one dated backup, including
one on a separate physical drive.

## Restore

Restore requires the same project configuration and database name used for the
backup. Restore `.env` from the password vault first, confirm the configured
raw/index paths, start MongoDB with `docker compose up -d mongodb`, and keep the
Diya API stopped. Verify the backup before authorizing replacement:

```powershell
.\.venv\Scripts\python.exe .\scripts\backup_diya.py verify "E:\DiyaBackups\diya-YYYYMMDDTHHMMSSZ"
.\.venv\Scripts\python.exe .\scripts\backup_diya.py restore "E:\DiyaBackups\diya-YYYYMMDDTHHMMSSZ" --confirm-restore
```

Restore checks the manifest and hashes again. It saves the current MongoDB
database temporarily before replacing it; if MongoDB restore fails, it attempts
to restore that safety dump. It also renames existing local roots to
`*.pre-restore-*` and reinstates them if the database restore fails. Keep those
directories until Diya starts and its conversations, knowledge, and documents
have been checked.

The included Compose setup is a local MongoDB container named `diya-mongodb`.
Installations using a remote or differently named MongoDB container need an
adapted dump/restore command; the script stops with an error rather than
silently omitting MongoDB data. No automated backup can replace periodic
restore drills on a separate machine.
