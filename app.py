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
from fpdf import FPDF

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


@app.route('/download-covenant/<int:signatory_id>')
def download_covenant(signatory_id):
    db = get_db()
    s = db.execute(
        'SELECT * FROM signatories WHERE id = ?', (signatory_id,)
    ).fetchone()

    if not s:
        flash('Signatory not found.', 'danger')
        return redirect(url_for('index'))

    pdf = FPDF(orientation='P', unit='mm', format='A4')
    pdf.add_page()

    cream_r, cream_g, cream_b = 253, 252, 242
    black_r, black_g, black_b = 0, 0, 0

    pdf.set_fill_color(cream_r, cream_g, cream_b)
    pdf.rect(0, 0, pdf.w, pdf.h, 'F')

    l_margin = 18
    r_margin = 18
    content_w = pdf.w - l_margin - r_margin

    pdf.set_draw_color(black_r, black_g, black_b)
    pdf.set_line_width(0.6)
    pdf.rect(8, 8, pdf.w - 16, pdf.h - 16)

    pdf.set_draw_color(200, 198, 190)
    pdf.set_line_width(0.15)
    pdf.rect(11, 11, pdf.w - 22, pdf.h - 22)

    pdf.set_xy(l_margin, 30)
    pdf.set_draw_color(black_r, black_g, black_b)
    pdf.set_line_width(0.5)
    pdf.line(l_margin, pdf.get_y(), pdf.w - r_margin, pdf.get_y())
    pdf.ln(5)

    corner_mark = 0.4
    pdf.set_line_width(0.3)
    x1, y1 = l_margin - 3, pdf.get_y() - 2
    x2, y2 = pdf.w - r_margin + 3, pdf.get_y() - 2
    sz = 5
    pdf.line(x1, y1 + sz, x1, y1)
    pdf.line(x1, y1, x1 + sz, y1)
    pdf.line(x2, y1 + sz, x2, y1)
    pdf.line(x2, y1, x2 - sz, y1)

    pdf.set_font('Times', 'B', 22)
    pdf.set_text_color(black_r, black_g, black_b)
    pdf.cell(content_w, 12, 'NLCF Worship Team Covenant 2026', align='C', new_x='LMARGIN', new_y='NEXT')

    pdf.set_font('Times', '', 11)
    pdf.set_text_color(100, 98, 95)
    pdf.cell(content_w, 7, 'New Life in Christ Fellowship', align='C', new_x='LMARGIN', new_y='NEXT')
    pdf.cell(content_w, 7, 'E. R. Ochoa Avenue, Butuan City', align='C', new_x='LMARGIN', new_y='NEXT')

    pdf.set_draw_color(black_r, black_g, black_b)
    pdf.set_line_width(0.3)
    y_line = pdf.get_y() + 4
    pdf.line(l_margin + 15, y_line, pdf.w - r_margin - 15, y_line)

    pdf.ln(16)

    name = s['name']
    covenant_text = (
        f'I, {name},\n\n'
        f'DO HEREBY SOLEMNLY COMMIT AND VOW TO THIS COVENANT, '
        f'SEALING THIS PLEDGE ON THE 27TH DAY OF JUNE, 2026, '
        f'AT NEW LIFE IN CHRIST FELLOWSHIP, '
        f'E. R. OCHOA AVENUE, BUTUAN CITY.'
    )

    pdf.set_font('Times', '', 11.5)
    pdf.set_text_color(black_r, black_g, black_b)
    pdf.multi_cell(content_w, 6.8, covenant_text, align='C')
    pdf.ln(5)

    ministry_label = s['ministry'] if s['ministry'] else 'Not Specified'
    pdf.set_font('Times', 'B', 11.5)
    pdf.cell(content_w, 8, f'Ministry: {ministry_label}', align='C', new_x='LMARGIN', new_y='NEXT')

    pdf.ln(12)

    pdf.set_font('Times', '', 11)
    pdf.cell(content_w, 7, '', align='L', new_x='LMARGIN', new_y='NEXT')

    try:
        raw = s['signature_data']
        if raw and raw.startswith('data:image'):
            b64 = raw.split(',', 1)[1]
            img_data = base64.b64decode(b64)
            img_stream = io.BytesIO(img_data)
            pdf.image(img_stream, x=l_margin, w=85, h=30)
    except Exception:
        pdf.set_font('Helvetica', '', 10)
        pdf.set_text_color(150, 148, 142)
        pdf.cell(content_w, 7, '(Signature unavailable)', align='L', new_x='LMARGIN', new_y='NEXT')

    pdf.ln(16)
    pdf.set_draw_color(200, 198, 190)
    pdf.set_line_width(0.2)
    pdf.line(l_margin + 20, pdf.get_y(), pdf.w - r_margin - 20, pdf.get_y())
    pdf.ln(5)

    pdf.set_font('Helvetica', '', 7.5)
    pdf.set_text_color(160, 158, 152)
    pdf.cell(content_w, 5, f'Signed on: {s["created_at"][:10] if s["created_at"] else "N/A"}', align='C', new_x='LMARGIN', new_y='NEXT')
    pdf.cell(content_w, 5, 'This document is computer-generated and is valid without a physical signature.', align='C', new_x='LMARGIN', new_y='NEXT')

    output = io.BytesIO()
    pdf.output(output)
    output.seek(0)

    safe_name = s['name'].replace(' ', '_')[:30]
    return Response(
        output.getvalue(),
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
