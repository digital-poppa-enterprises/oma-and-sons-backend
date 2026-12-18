"""
gdrive_storage/storage.py
==========================
Django storage backend that uploads product images to Google Drive and
returns a publicly-accessible direct-view URL for each file.

WHAT THIS FILE DOES
-------------------
  - Provides GoogleDriveStorage, a drop-in Django Storage subclass.
  - When Django Admin saves a product image, _save() uploads the bytes
    to a configured Google Drive folder and returns the Drive file ID.
  - That ID is stored in the product's ImageField column in the database.
  - When a serializer calls product.image.url, url() converts the stored
    ID to: https://drive.google.com/uc?export=view&id=<FILE_ID>
  - That URL is an HTTP-accessible binary — it works in <img src="…"> tags
    as long as the file is shared publicly (handled automatically by _save).

WHAT THIS FILE CANNOT DO WITHOUT CREDENTIALS
--------------------------------------------
  _build_service() requires GDRIVE_SERVICE_ACCOUNT_JSON to be set.
  Without it, every upload attempt raises RuntimeError with a clear message.
  The storage class can be imported and used in settings without credentials,
  but any actual upload or download will fail until the env var is set.

REQUIRED MANUAL STEPS IN oma-and-sons-backend
----------------------------------------------
See the README section "Connecting Google Drive to the Product Image Field".
Short summary:
  1. pip install google-api-python-client>=2.100.0 google-auth>=2.23.0
  2. Copy gdrive_storage/ into the backend project root.
  3. Add "gdrive_storage" to INSTALLED_APPS.
  4. Set DEFAULT_FILE_STORAGE or use per-field storage= (see below).
  5. Set environment variables (see ENVIRONMENT VARIABLES below).

ENVIRONMENT VARIABLES
---------------------
  GDRIVE_SERVICE_ACCOUNT_JSON  (required)
      Full JSON text of a Google service-account key file.
      Do not add quotes around it in the Vercel dashboard.
      Example shell export:
          export GDRIVE_SERVICE_ACCOUNT_JSON="$(cat service-account-key.json)"

  GDRIVE_FOLDER_ID  (recommended)
      ID of the Google Drive folder where images are stored.
      Found in the Drive URL: drive.google.com/drive/folders/<FOLDER_ID>
      If omitted, files land in the service account's root Drive (messy).

  GDRIVE_PUBLIC_SHARE  (default: "true")
      Set to "true" to automatically grant anyone-with-link Viewer permission
      after upload.  Required for the storefront to serve images publicly.
      Set to "false" only if you are serving images through a signed-URL proxy.

IMAGE DELIVERY NOTE
-------------------
  Standard Google Drive sharing links  (drive.google.com/file/d/ID/view)
  are NOT suitable for <img src="…"> use — they serve an HTML viewer page.

  This backend uses the direct export URL:
      https://drive.google.com/uc?export=view&id=FILE_ID
  which serves the raw image bytes directly.

  Known limitation: Google may throttle or redirect this URL for high-traffic
  storefronts.  If you encounter this, migrate to Cloudinary or Supabase
  Storage by swapping DEFAULT_FILE_STORAGE in settings.py — the frontend
  resolveUrl() function handles both absolute URLs and relative paths, so no
  frontend changes are required after migration.
"""

import io
import json
import logging
import mimetypes
import os

from django.core.files.storage import Storage
from django.utils.deconstruct  import deconstructible

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _build_service():
    """
    Build and return an authenticated Google Drive API service object.

    Credentials are loaded from the GDRIVE_SERVICE_ACCOUNT_JSON environment
    variable.  Raises RuntimeError with a human-readable message if the
    variable is missing or contains invalid JSON.

    The google-api-python-client and google-auth packages must be installed.
    """
    try:
        from google.oauth2             import service_account
        from googleapiclient.discovery import build
    except ImportError:
        raise RuntimeError(
            "google-api-python-client and google-auth are required. "
            "Run: pip install google-api-python-client google-auth"
        )

    raw = os.environ.get("GDRIVE_SERVICE_ACCOUNT_JSON", "")
    if not raw:
        raise RuntimeError(
            "GDRIVE_SERVICE_ACCOUNT_JSON is not set. "
            "See the README for setup instructions."
        )

    try:
        info = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"GDRIVE_SERVICE_ACCOUNT_JSON is not valid JSON: {exc}"
        ) from exc

    creds = service_account.Credentials.from_service_account_info(
        info,
        scopes=["https://www.googleapis.com/auth/drive"],
    )
    # cache_discovery=False avoids a stale discovery-doc cache on serverless hosts
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def _make_public(service, file_id):
    """Grant 'reader' permission to anyone with the link."""
    service.permissions().create(
        fileId=file_id,
        body={"type": "anyone", "role": "reader"},
    ).execute()


def _direct_url(file_id):
    """
    Return the direct-view URL for a Drive file.
    This URL serves the raw image bytes and works in <img src="…"> tags
    when the file has been shared publicly.
    """
    return f"https://drive.google.com/uc?export=view&id={file_id}"


# ---------------------------------------------------------------------------
# Storage backend
# ---------------------------------------------------------------------------

@deconstructible
class GoogleDriveStorage(Storage):
    """
    Django Storage backend backed by Google Drive.

    Usage option A — project-wide default (all file/image fields):
        # settings.py
        DEFAULT_FILE_STORAGE = "gdrive_storage.storage.GoogleDriveStorage"

    Usage option B — per field (recommended: scope to product images only):
        # products/models.py
        from gdrive_storage.storage import GoogleDriveStorage

        class Product(models.Model):
            image = models.ImageField(
                upload_to="products/",
                storage=GoogleDriveStorage(),
                blank=True,
                null=True,
            )

    The @deconstructible decorator is required so Django's migration framework
    can serialise the storage= argument when generating or applying migrations.

    The name stored in the ImageField column is the Drive file ID (a short
    opaque string such as "1AbCdEfGhIjKlMnOpQrStUvWxYz").
    url() converts that ID to the public direct-view URL on demand.
    """

    def _save(self, name, content):
        """
        Upload content to Google Drive and return the Drive file ID.

        The file ID (not the original filename) is stored in the ImageField
        column in the database.  Django's Storage contract requires _save()
        to return the name under which the file was stored.
        """
        service     = _build_service()
        folder_id   = os.environ.get("GDRIVE_FOLDER_ID", "")
        make_public = os.environ.get("GDRIVE_PUBLIC_SHARE", "true").lower() == "true"

        mime_type, _ = mimetypes.guess_type(name)
        mime_type    = mime_type or "application/octet-stream"

        file_metadata = {"name": name}
        if folder_id:
            file_metadata["parents"] = [folder_id]

        # Materialise the file into a BytesIO buffer.
        # Django's ImageField may hand us a lazy InMemoryUploadedFile.
        content.seek(0)
        raw_bytes = content.read()

        try:
            from googleapiclient.http import MediaIoBaseUpload
        except ImportError:
            raise RuntimeError(
                "google-api-python-client is not installed. "
                "Run: pip install google-api-python-client"
            )

        media  = MediaIoBaseUpload(io.BytesIO(raw_bytes), mimetype=mime_type)
        result = service.files().create(
            body=file_metadata,
            media_body=media,
            fields="id",
        ).execute()

        file_id = result["id"]
        logger.info("Uploaded '%s' to Google Drive as file ID %s", name, file_id)

        if make_public:
            _make_public(service, file_id)
            logger.info("Made Drive file %s publicly accessible", file_id)

        # Return the Drive file ID — Django stores this in the DB column.
        return file_id

    def _open(self, name, mode="rb"):
        """
        Download a file from Drive by its ID and return it as a Django File.
        Used by Django internals (e.g. FileResponse); not called by the
        storefront (which fetches images directly from the public URL).
        """
        from django.core.files.base import ContentFile

        service = _build_service()
        data    = service.files().get_media(fileId=name).execute()
        return ContentFile(data, name=name)

    def exists(self, name):
        """
        Return True if a Drive file with this ID exists.
        Django calls this before _save() to decide whether to append a suffix.
        Since Drive file IDs are globally unique, collisions are impossible;
        we return False to skip the existence check in the common upload case.
        """
        if not name:
            return False
        try:
            service = _build_service()
            service.files().get(fileId=name, fields="id").execute()
            return True
        except Exception:
            return False

    def url(self, name):
        """
        Return the publicly-accessible URL for the stored file.

        name is the Drive file ID as stored in the ImageField column.
        Returns the direct-view URL: https://drive.google.com/uc?export=view&id=…

        Special cases:
          - Empty or None name → return "" (gracefully handles missing images).
          - Already-absolute URL → return as-is (supports legacy/migrated records
            that stored a full URL instead of a file ID).
        """
        if not name:
            return ""
        if name.startswith("https://") or name.startswith("http://"):
            return name
        return _direct_url(name)

    def delete(self, name):
        """
        Delete the file from Google Drive.
        Called by Django Admin when a user replaces or removes an image.
        Failures are logged but not re-raised so they do not break Admin.
        """
        if not name:
            return
        try:
            service = _build_service()
            service.files().delete(fileId=name).execute()
            logger.info("Deleted Drive file %s", name)
        except Exception as exc:
            logger.warning("Could not delete Drive file %s: %s", name, exc)

    def size(self, name):
        """Return the file size in bytes, or 0 on failure."""
        try:
            service = _build_service()
            meta    = service.files().get(fileId=name, fields="size").execute()
            return int(meta.get("size", 0))
        except Exception:
            return 0

    def listdir(self, path):
        """
        List the contents of a 'directory'.
        Not meaningful for Drive file IDs — returns empty lists.
        Django's collectstatic machinery may call this; it is safe to no-op.
        """
        return [], []
