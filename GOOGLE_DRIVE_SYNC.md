# Automatic Google Drive sync

The application can poll selected Drive folders recursively every 15 minutes while the server is running. A read-only Google connection downloads supported new or changed files, extracts and filters business evidence, marks it pending, and indexes it through the existing knowledge-base pipeline. No golden tests are triggered by this worker.

## Connect and activate

1. Enable the Google Drive API in the Google Cloud project used by your credentials. Either supply a service-account JSON and share the source folder with its email as Viewer, or supply an authorized-user JSON containing a refresh token authorized for `https://www.googleapis.com/auth/drive.readonly`. A web OAuth client configuration alone is insufficient. The chat connector's login is not an application credential.
2. Keep the credential JSON outside version control, for example under ignored `var/credentials/`, and set `DRIVE_SYNC_CREDENTIALS` to its actual path. Do not paste secrets into chat or commit them.
3. Set these values in `.env`:

   ```dotenv
   DRIVE_SYNC_ENABLED=true
   DRIVE_SYNC_FOLDER_IDS=1SXfS7RsqAbO7YqoMxI9K85jlt5Yp2pVh
   DRIVE_SYNC_CREDENTIALS=var/credentials/google-drive.json
   DRIVE_SYNC_INTERVAL_S=900
   DRIVE_SYNC_MIN_FREE_MB=1024
   DRIVE_SYNC_MAX_FILE_MB=50
   ```

   The folder ID above was verified through the connected Drive account as `URBAN MONEY `. Add other explicitly selected folder IDs separated by commas; this does not sync the whole account.
4. Run `python sync_google_drive.py` using the application's Python environment to verify credentials, downloads, and indexing. Inspect `python sync_google_drive.py --status`, then restart the server to start polling. The first poll waits for startup warmup to finish. Run only the persistent local/Pinecone vector-store configuration used by this app for unattended indexing.

## Status and behavior

- Last run: `var/drive_sync/last_report.json`. `complete` means the scan and supported-file indexing succeeded; inspect `skipped` for unsupported/oversized files. `partial` means file or index failures remain. `blocked` records missing configuration, credentials, or disk space.
- State: `var/drive_sync/state.json`. Unchanged downloaded files are skipped. Failed downloads retry next poll; indexing retries even when downloads were already recorded. A process lock prevents overlapping Drive workers.
- Pending evidence: configured KB root, `Drive Imports/Automatic/<Drive ID>.md`. Prior automatic reference bytes are retained in `var/drive_sync/revisions/` when content changes. Original download scratch files are removed after extraction. Existing snapshot/structured sources remain intact and may overlap on the initial scan.
- Google Docs export as text, Sheets as XLSX, and Slides as PDF. When Sheets export exceeds Google's limit, the sync reads formatted values in bounded row batches through Sheets API, retaining tab names and header context. Enable Google Sheets API in the credential's Cloud project; the existing Drive read-only scope is sufficient. Failed batches leave the previous reference and version intact for retry.
- Extensionless documents and images are identified by Drive MIME type. PowerPoint slide text and ZIP-contained supported documents are extracted locally. ZIP members use assigned scratch paths, never archive paths; nested archives are excluded and reported. Compressed downloads and total expanded archive sizes are bounded by `DRIVE_SYNC_MAX_FILE_MB`, with at most 2000 ZIP entries. Videos require a transcript; shortcuts require explicit selection of the target folder. Temporary Word lock files (`~$...`) and system files are intentionally skipped. Reports include file names and specific skip reasons, plus unsupported ZIP member details.
- Customer-specific evidence and PAN-bearing passages are excluded using the existing snapshot safety filters. A file without qualifying business evidence is recorded as excluded. This is a conservative heuristic, not lender approval or a complete sensitive-data classifier.
- Remote deletion or lost access does not delete local archived evidence. Polling stops when the application stops; it is not a Windows background service. Multiple server workers share the download lock, but this does not coordinate other machines.
- The default disk guard requires at least 1 GiB plus the next file's download allowance. Check free space before activation; no existing data is automatically removed to make room.

Google API reference: https://developers.google.com/workspace/drive/api/guides/manage-downloads
