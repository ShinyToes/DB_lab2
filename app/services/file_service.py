"""
File service.

Handles file storage logic: saving uploaded files, retrieving file records,
and deleting files (both disk and database).
"""

import os
import uuid
from datetime import datetime
from flask import current_app
from app.extensions import db
from app.models import File

UPLOAD_DIR = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "static", "uploads"
)


def save_uploaded_file(uploaded_file, related_table, related_id):
    """Save uploaded file to disk and create a File record.

    Args:
        uploaded_file: A Werkzeug FileStorage object.
        related_table: The name of the related DB table (string).
        related_id: The ID of the related record.

    Returns:
        The newly created File model instance.
    """
    # Generate unique filename
    ext = os.path.splitext(uploaded_file.filename)[1]
    unique_name = f"{uuid.uuid4().hex}{ext}"

    # Determine file type from extension
    ext_lower = ext.lower()
    if ext_lower in (".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp"):
        file_type = "image"
    elif ext_lower in (".mp4", ".avi", ".mov", ".mkv", ".wmv"):
        file_type = "video"
    else:
        file_type = "document"

    # Create target directory
    target_dir = os.path.join(UPLOAD_DIR, related_table, str(related_id))
    os.makedirs(target_dir, exist_ok=True)

    # Write file to disk
    file_path = os.path.join(target_dir, unique_name)
    uploaded_file.save(file_path)

    # Build relative path for DB storage
    relative_path = os.path.join(
        "uploads", related_table, str(related_id), unique_name
    ).replace("\\", "/")

    file_record = File(
        file_name=uploaded_file.filename,
        file_type=file_type,
        file_path=relative_path,
        related_table=related_table,
        related_id=str(related_id),
        file_size=os.path.getsize(file_path),
    )
    db.session.add(file_record)
    db.session.commit()

    return file_record


def get_files_for_record(table_name, record_id):
    """Retrieve all File records associated with a given record.

    Args:
        table_name: The related DB table name (string).
        record_id: The related record ID.

    Returns:
        List of File instances, ordered by upload_time descending.
    """
    return (
        File.query
        .filter_by(related_table=table_name, related_id=str(record_id))
        .order_by(File.upload_time.desc())
        .all()
    )


def delete_file_record(file_id):
    """Delete a File record and remove the associated file from disk.

    Args:
        file_id: The primary key of the File record to delete.

    Returns:
        True if the file was found and deleted, False otherwise.
    """
    file_record = File.query.get(file_id)
    if file_record:
        full_path = os.path.join(
            os.path.dirname(UPLOAD_DIR), file_record.file_path
        )
        if os.path.exists(full_path):
            os.remove(full_path)
        db.session.delete(file_record)
        db.session.commit()
        return True
    return False
