import os
from flask import Blueprint, request, jsonify, flash, redirect, url_for, current_app, send_from_directory
from flask_login import login_required
from app.extensions import db
from app.models import File
from app.services.file_service import save_uploaded_file, delete_file_record, get_files_for_record
from app.utils.resource_access import authorize_attachment

file_bp = Blueprint('file', __name__)


@file_bp.route('/upload/<table>/<record_id>', methods=['POST'])
@login_required
def upload_file(table, record_id):
    authorize_attachment(table, record_id, write=True)
    uploaded_file = request.files.get('file')
    if not uploaded_file or not uploaded_file.filename:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'message': '请选择文件'}), 400
        flash('请选择文件', 'warning')
        return redirect(request.referrer or url_for('student.list_students'))

    try:
        file_record = save_uploaded_file(uploaded_file, table, record_id)

        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({
                'success': True,
                'message': '文件上传成功',
                'file': {
                    'file_id': file_record.file_id,
                    'file_name': file_record.file_name,
                    'file_size': file_record.file_size,
                    'upload_time': file_record.upload_time.strftime('%Y-%m-%d %H:%M'),
                }
            })

        flash('文件上传成功', 'success')
        return redirect(request.referrer or url_for('student.list_students'))
    except Exception as e:
        db.session.rollback()
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'message': str(e)}), 500
        flash(f'文件上传失败: {str(e)}', 'danger')
        return redirect(request.referrer or url_for('student.list_students'))


@file_bp.route('/<int:file_id>/download')
@login_required
def download_file(file_id):
    file_record = File.query.get_or_404(file_id)
    authorize_attachment(file_record.related_table, file_record.related_id)

    # Resolve the full path on disk
    base_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static')
    full_dir = os.path.join(base_dir, os.path.dirname(file_record.file_path))
    filename = os.path.basename(file_record.file_path)

    if not os.path.isabs(full_dir):
        full_dir = os.path.abspath(full_dir)

    if not os.path.isfile(os.path.join(full_dir, filename)):
        flash('文件未找到，可能已被删除', 'warning')
        return redirect(request.referrer or url_for('student.list_students'))

    return send_from_directory(
        full_dir,
        filename,
        download_name=file_record.file_name,
        as_attachment=True,
    )


@file_bp.route('/<int:file_id>/delete', methods=['POST'])
@login_required
def delete_file(file_id):
    file_record = File.query.get_or_404(file_id)
    authorize_attachment(file_record.related_table, file_record.related_id, write=True)
    try:
        success = delete_file_record(file_id)
        if not success:
            raise Exception('文件记录不存在或删除失败')

        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': True, 'message': '文件已删除'})
        flash('文件已删除', 'success')
    except Exception as e:
        db.session.rollback()
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'message': str(e)}), 500
        flash(f'删除失败: {str(e)}', 'danger')

    return redirect(request.referrer or url_for('student.list_students'))


@file_bp.route('/list/<table>/<record_id>')
@login_required
def list_files(table, record_id):
    authorize_attachment(table, record_id)
    files = get_files_for_record(table, record_id)

    result = []
    for f in files:
        result.append({
            'file_id': f.file_id,
            'file_name': f.file_name,
            'file_type': f.file_type,
            'file_size': f.file_size,
            'upload_time': f.upload_time.strftime('%Y-%m-%d %H:%M') if f.upload_time else '',
        })
    return jsonify(result)
