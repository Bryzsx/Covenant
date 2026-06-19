import os
import csv
import io
import base64
import tempfile
import sqlite3
from datetime import datetime
from functools import wraps

from flask import (
    Flask, render_template, request, redirect, url_for,
    flash, session, g, Response, jsonify
)
from werkzeug.security import generate_password_hash, check_password_hash
from openpyxl import Workbook
from openpyxl.drawing.image import Image as XlImage
from PIL import Image
import fitz

app = Flask(__name__)
app.secret_key = os.environ.get(
    'SECRET_KEY',
    'nlcf-wtc-secret-key-change-in-production-2026'
)

DB_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    'covenant.db'
)


def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(exception):
    db = g.pop('db', None)
    if db is not None:
        db.close()


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.executescript('''
        CREATE TABLE IF NOT EXISTS signatories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            ministry TEXT NOT NULL DEFAULT '',
            signature_data TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS admin (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL
        );
    ''')

    try:
        db.execute("ALTER TABLE signatories ADD COLUMN temp TEXT")
    except Exception:
        pass
    db.commit()
    db.close()


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('admin_logged_in'):
            flash('Please login to access the admin dashboard.', 'warning')
            return redirect(url_for('admin_login'))
        return f(*args, **kwargs)
    return decorated


def has_admin():
    db = sqlite3.connect(DB_PATH)
    count = db.execute('SELECT COUNT(*) FROM admin').fetchone()[0]
    db.close()
    return count > 0


init_db()


@app.route('/')
def index():
    return render_template('index.html')


@app.route('/sign', methods=['POST'])
def sign():
    name = request.form.get('name', '').strip()
    ministry = request.form.get('ministry', '')
    signature = request.form.get('signature', '')

    errors = []
    if not name:
        errors.append('Please enter your full name.')
    if len(name) > 200:
        errors.append('Name is too long.')
    if ministry and ministry not in ('Music', 'Media', 'Both'):
        errors.append('Invalid ministry selection.')
    if not signature:
        errors.append('Please provide your signature.')
    if len(signature) > 500000:
        errors.append('Signature data is too large.')

    if errors:
        return jsonify({'success': False, 'errors': errors}), 400

    db = get_db()
    cursor = db.execute(
        'INSERT INTO signatories (name, ministry, signature_data) VALUES (?, ?, ?)',
        (name, ministry, signature)
    )
    db.commit()
    signatory_id = cursor.lastrowid

    return jsonify({'success': True, 'name': name, 'id': signatory_id})


@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')

        if not username or not password:
            flash('Please enter username and password.', 'danger')
            return render_template('admin_login.html', no_admin=not has_admin())

        db = get_db()
        admin_user = db.execute(
            'SELECT * FROM admin WHERE username = ?', (username,)
        ).fetchone()

        if admin_user and check_password_hash(admin_user['password_hash'], password):
            session['admin_logged_in'] = True
            session['admin_username'] = username
            flash('Welcome to the admin dashboard!', 'success')
            return redirect(url_for('admin_dashboard'))
        else:
            flash('Invalid username or password.', 'danger')

    return render_template('admin_login.html', no_admin=not has_admin())


@app.route('/admin/logout')
def admin_logout():
    session.clear()
    flash('You have been logged out.', 'info')
    return redirect(url_for('admin_login'))


@app.route('/admin/dashboard')
@admin_required
def admin_dashboard():
    db = get_db()
    signatories = db.execute(
        'SELECT * FROM signatories ORDER BY created_at DESC'
    ).fetchall()
    return render_template(
        'admin_dashboard.html',
        signatories=signatories,
        count=len(signatories)
    )


@app.route('/admin/export/csv')
@admin_required
def export_csv():
    db = get_db()
    signatories = db.execute(
        'SELECT name, ministry, signature_data, created_at FROM signatories ORDER BY created_at DESC'
    ).fetchall()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['Name', 'Ministry', 'Signature (base64)', 'Date Signed'])
    for s in signatories:
        writer.writerow([s['name'], s['ministry'], s['signature_data'], s['created_at']])

    output.seek(0)
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={
            'Content-Disposition': 'attachment; filename=signatories.csv',
            'Content-Type': 'text/csv; charset=utf-8'
        }
    )


@app.route('/admin/export/excel')
@admin_required
def export_excel():
    db = get_db()
    signatories = db.execute(
        'SELECT name, ministry, signature_data, created_at FROM signatories ORDER BY created_at DESC'
    ).fetchall()

    wb = Workbook()
    ws = wb.active
    ws.title = 'Signatories'

    headers = ['Name', 'Ministry', 'Signature', 'Date Signed']
    ws.append(headers)

    ws.column_dimensions['A'].width = 35
    ws.column_dimensions['B'].width = 20
    ws.column_dimensions['C'].width = 28
    ws.column_dimensions['D'].width = 22

    tmp_dir = tempfile.mkdtemp()

    for idx, s in enumerate(signatories):
        row = idx + 2
        ws.cell(row=row, column=1, value=s['name'])
        ws.cell(row=row, column=2, value=s['ministry'])
        ws.cell(row=row, column=4, value=s['created_at'])

        try:
            raw = s['signature_data']
            if raw and raw.startswith('data:image'):
                b64 = raw.split(',', 1)[1]
                img_data = base64.b64decode(b64)

                tmp_path = os.path.join(tmp_dir, f'sig_{idx}.png')
                with open(tmp_path, 'wb') as f:
                    f.write(img_data)

                img = XlImage(tmp_path)
                img.width = 180
                img.height = 50
                ws.add_image(img, f'C{row}')
        except Exception:
            pass

        ws.row_dimensions[row].height = 55

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    try:
        for f in os.listdir(tmp_dir):
            os.remove(os.path.join(tmp_dir, f))
        os.rmdir(tmp_dir)
    except Exception:
        pass

    return Response(
        output.getvalue(),
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={
            'Content-Disposition':
                'attachment; filename=signatories.xlsx'
        }
    )


COVENANT_TEMPLATE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    'static',
    'covenant_template.pdf'
)
COVENANT_FONT = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    'fonts',
    'DMSerifDisplay-Regular.ttf'
)
PEACH = (255 / 255, 241 / 255, 227 / 255)
BODY_FONT_SIZE = 21.1
BODY_BASELINES = [296, 325.2, 354.5, 383.8]
BODY_REDACT = fitz.Rect(28, 262, 568, 392)
BODY_MAX_WIDTHS = [525.6, 528.3, 456.3, 466.9]
NAME_UNDERLINE_Y = 298.5
PAGE_WIDTH = 595.5
SIG_RECT = fitz.Rect(202, 415, 393, 458)
COVENANT_FONT_NAME = 'DMSerif'


def _covenant_font():
    return fitz.Font(fontfile=COVENANT_FONT)


def _text_width(text, font, fontsize):
    return font.text_length(text, fontsize=fontsize)


def _measure_rendered_width(text, fontsize):
    doc = fitz.open()
    page = doc.new_page()
    page.insert_font(fontname=COVENANT_FONT_NAME, fontfile=COVENANT_FONT)
    page.insert_text(
        (0, 100),
        text,
        fontname=COVENANT_FONT_NAME,
        fontsize=fontsize,
        color=(0, 0, 0)
    )
    for block in page.get_text('dict')['blocks']:
        if block.get('type') != 0:
            continue
        for line in block['lines']:
            for span in line['spans']:
                bbox = span['bbox']
                doc.close()
                return bbox[2] - bbox[0]
    doc.close()
    return _text_width(text, _covenant_font(), fontsize)


def _fit_body_font_size(lines, max_widths, fontsize):
    while fontsize >= 16:
        if all(
            _measure_rendered_width(line, fontsize) <= max_width
            for line, max_width in zip(lines, max_widths)
        ):
            return fontsize
        fontsize -= 0.05
    return fontsize


def _insert_centered_line(page, text, baseline, fontsize):
    width = _measure_rendered_width(text, fontsize)
    x = (PAGE_WIDTH - width) / 2
    page.insert_text(
        (x, baseline),
        text,
        fontname=COVENANT_FONT_NAME,
        fontsize=fontsize,
        color=(0, 0, 0)
    )
    return width


def _signature_png_bytes(raw):
    b64 = raw.split(',', 1)[1]
    img_data = base64.b64decode(b64)
    img = Image.open(io.BytesIO(img_data)).convert('RGBA')
    pixels = img.load()
    width, height = img.size
    for y in range(height):
        for x in range(width):
            r, g, b, a = pixels[x, y]
            if r > 240 and g > 240 and b > 240:
                pixels[x, y] = (r, g, b, 0)
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return buf.getvalue()


def _render_covenant_body(page, name, fontsize):
    lines = [
        f'I, {name}, DO HEREBY SOLEMNLY COMMIT AND',
        'VOW TO THIS COVENANT, SEALING THIS PLEDGE ON THE',
        '27TH DAY OF JUNE, 2026, AT NEW LIFE IN CHRIST',
        'FELLOWSHIP, E. R. OCHOA AVENUE, BUTUAN CITY.',
    ]

    page.add_redact_annot(BODY_REDACT, fill=PEACH)
    page.apply_redactions()

    page.insert_font(fontname=COVENANT_FONT_NAME, fontfile=COVENANT_FONT)

    for line, baseline in zip(lines, BODY_BASELINES):
        _insert_centered_line(page, line, baseline, fontsize)

    prefix_w = _measure_rendered_width('I, ', fontsize)
    name_w = _measure_rendered_width(name, fontsize)
    line_w = _measure_rendered_width(lines[0], fontsize)
    name_x = (PAGE_WIDTH - line_w) / 2 + prefix_w
    page.draw_line(
        fitz.Point(name_x, NAME_UNDERLINE_Y),
        fitz.Point(name_x + name_w, NAME_UNDERLINE_Y),
        color=(0, 0, 0),
        width=0.5
    )


@app.route('/download-covenant/<int:signatory_id>')
def download_covenant(signatory_id):
    db = get_db()
    s = db.execute(
        'SELECT * FROM signatories WHERE id = ?', (signatory_id,)
    ).fetchone()

    if not s:
        flash('Signatory not found.', 'danger')
        return redirect(url_for('index'))

    if not os.path.isfile(COVENANT_TEMPLATE):
        flash('Covenant template is unavailable. Please contact an administrator.', 'danger')
        return redirect(url_for('index'))

    if not os.path.isfile(COVENANT_FONT):
        flash('Covenant font is unavailable. Please contact an administrator.', 'danger')
        return redirect(url_for('index'))

    name = s['name']
    lines = [
        f'I, {name}, DO HEREBY SOLEMNLY COMMIT AND',
        'VOW TO THIS COVENANT, SEALING THIS PLEDGE ON THE',
        '27TH DAY OF JUNE, 2026, AT NEW LIFE IN CHRIST',
        'FELLOWSHIP, E. R. OCHOA AVENUE, BUTUAN CITY.',
    ]
    fontsize = _fit_body_font_size(lines, BODY_MAX_WIDTHS, BODY_FONT_SIZE)

    try:
        doc = fitz.open(COVENANT_TEMPLATE)
        page = doc[0]

        _render_covenant_body(page, name, fontsize)

        raw = s['signature_data']
        if raw and raw.startswith('data:image'):
            img_data = _signature_png_bytes(raw)
            page.insert_image(SIG_RECT, stream=img_data)

        output = doc.tobytes()
        doc.close()
    except Exception:
        flash('Unable to generate covenant PDF. Please try again.', 'danger')
        return redirect(url_for('index'))

    safe_name = s['name'].replace(' ', '_')[:30]
    return Response(
        output,
        mimetype='application/pdf',
        headers={
            'Content-Disposition': f'attachment; filename=covenant_{safe_name}.pdf'
        }
    )


@app.route('/admin/edit/<int:signatory_id>', methods=['POST'])
@admin_required
def admin_edit(signatory_id):
    name = request.form.get('name', '').strip()
    ministry = request.form.get('ministry', '')

    if not name or (ministry and ministry not in ('Music', 'Media', 'Both')):
        flash('Invalid name or ministry.', 'danger')
        return redirect(url_for('admin_dashboard'))

    db = get_db()
    db.execute(
        'UPDATE signatories SET name = ?, ministry = ? WHERE id = ?',
        (name, ministry, signatory_id)
    )
    db.commit()
    flash('Signatory updated successfully.', 'success')
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/delete/<int:signatory_id>', methods=['POST'])
@admin_required
def admin_delete(signatory_id):
    db = get_db()
    db.execute('DELETE FROM signatories WHERE id = ?', (signatory_id,))
    db.commit()
    flash('Signatory deleted.', 'success')
    return redirect(url_for('admin_dashboard'))


if __name__ == '__main__':
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == 'seed_admin':
        username = input('Admin username (default: admin): ').strip() or 'admin'
        password = input('Admin password: ').strip()
        while not password:
            password = input('Password cannot be empty. Enter password: ').strip()

        db = sqlite3.connect(DB_PATH)
        existing = db.execute(
            'SELECT id FROM admin WHERE username = ?', (username,)
        ).fetchone()

        if existing:
            db.execute(
                'UPDATE admin SET password_hash = ? WHERE username = ?',
                (generate_password_hash(password), username)
            )
            print(f'Updated password for admin user "{username}".')
        else:
            db.execute(
                'INSERT INTO admin (username, password_hash) VALUES (?, ?)',
                (username, generate_password_hash(password))
            )
            print(f'Created admin user "{username}".')
        db.commit()
        db.close()
    else:
        app.run(host='0.0.0.0', debug=True)
