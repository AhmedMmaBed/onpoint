from flask import Blueprint, render_template, request, redirect, url_for, flash, session, jsonify
from flask_babel import _
from datetime import datetime, date
from utils.db import get_db_connection
from utils.auth import login_required
from utils.rbac import require_permission
from utils.document_utils import get_document_expiry_alerts
from utils.settings_utils import get_system_settings
from utils.license import verify_license_key, get_current_license_info, save_license_key

main_bp = Blueprint('main', __name__)

@main_bp.route('/set_language/<code>')
def set_language(code):
    """
    Route to switch language (ar/en) and redirect back.
    """
    if code in ['ar', 'en']:
        session['lang'] = code
    return redirect(request.referrer or url_for('main.index'))

@main_bp.route('/')
def index():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    
    conn = get_db_connection()
    current_month = datetime.now().month
    current_year = datetime.now().year
    
    # التحقق من الترخيص
    license_info = get_current_license_info()
    license_days_left = license_info.get('days_left', 0)
    
    # تنبيهات انتهاء الصلاحية
    expiry_alerts = get_document_expiry_alerts()
    
    # إحصائيات سريعة
    stats = {
        'total_employees': conn.execute('SELECT COUNT(*) FROM employees').fetchone()[0],
        'on_leave': conn.execute('''
            SELECT COUNT(*) FROM leave_requests 
            WHERE status = 'approved' 
            AND DATE('now') BETWEEN start_date AND end_date
        ''').fetchone()[0],
        'attendance_today': conn.execute('''
            SELECT COUNT(DISTINCT employee_id) FROM attendance_records 
            WHERE DATE(check_time) = DATE('now')
        ''').fetchone()[0]
    }
    
    pass # conn.close() removed to prevent leak in Flask g
    
    return render_template('index.html', 
                         current_month=current_month, 
                         current_year=current_year,
                         license_days_left=license_days_left,
                         expiry_alerts=expiry_alerts,
                         stats=stats)

@main_bp.route('/settings')
@login_required
@require_permission('admin.settings')
def settings():
    settings_data = get_system_settings() or {}
    return render_template('settings.html', settings=settings_data)

@main_bp.route('/settings/update', methods=['POST'])
@login_required
@require_permission('admin.settings')
def update_settings():
    app_name = request.form['app_name']
    company_name = request.form['company_name']
    currency_name = request.form['currency_name']
    currency_symbol = request.form['currency_symbol']
    currency_code = request.form.get('currency_code', 'SAR')
    currency_position = request.form['currency_position']
    working_hours_per_day = int(request.form['working_hours_per_day'])
    company_address = request.form['company_address']
    company_phone = request.form['company_phone']
    company_email = request.form['company_email']
    default_language = request.form.get('default_language', 'ar')
    timezone = request.form.get('timezone', 'Asia/Riyadh')
    weekend_days = request.form.get('weekend_days', 'Fri,Sat')
    work_start_time = request.form.get('work_start_time', '08:00')
    work_end_time = request.form.get('work_end_time', '16:00')
    
    conn = get_db_connection()
    conn.execute('''
        UPDATE system_settings SET 
        app_name=?, company_name=?, currency_name=?, currency_symbol=?, 
        currency_code=?, currency_position=?, working_hours_per_day=?, company_address=?, 
        company_phone=?, company_email=?, default_language=?, timezone=?, weekend_days=?, work_start_time=?, work_end_time=?, updated_at=CURRENT_TIMESTAMP
        WHERE id=1
    ''', (app_name, company_name, currency_name, currency_symbol, 
          currency_code, currency_position, working_hours_per_day, company_address, 
          company_phone, company_email, default_language, timezone, weekend_days, work_start_time, work_end_time))
    conn.commit()
    pass # conn.close() removed to prevent leak in Flask g
    
    flash(_('msg.settings_saved'), 'success')
    return redirect(url_for('main.settings'))

@main_bp.route('/license', methods=['GET', 'POST'])
def license_page():
    if request.method == 'POST':
        req_type = request.form.get('type')
        
        if req_type == 'logout':
            from utils.license import logout_license
            logout_license()
            flash(_('تم تسجيل الخروج وإلغاء التفعيل بنجاح'), 'success')
            return redirect(url_for('main.license_page'))

        if req_type == 'login':
            # Activation by Login
            username = request.form.get('username')
            password = request.form.get('password')
            
            from utils.license import activate_license_by_login
            ok, msg = activate_license_by_login(username, password)
            
            if ok:
                flash(_('msg.license_activated'), 'success')
                return redirect(url_for('main.index'))
            else:
                flash(_('error.license_activation_failed') + f': {msg}', 'error')
                
        else:
            # Manual Key Activation
            key = request.form.get('license_key', '').strip()
            from utils.license import verify_license_full_flow
            # Unpack safely (ok, msg)
            res = verify_license_full_flow(key)
            ok = res[0]
            msg = res[1] if len(res) > 1 else "Unknown"
            
            if ok:
                save_license_key(key)
                flash(_('msg.license_activated'), 'success')
                return redirect(url_for('main.index'))
            else:
                flash(_('error.license_activation_failed') + f': {msg}', 'error')
    
    info = get_current_license_info()
    return render_template('license.html', info=info)

# نقاط النهاية API
@main_bp.route('/api/stats')
@login_required
def api_stats():
    conn = get_db_connection()
    
    # إحصائيات سريعة
    total_employees = conn.execute('SELECT COUNT(*) as count FROM employees').fetchone()['count']
    total_salaries = conn.execute('SELECT COUNT(*) as count FROM salaries').fetchone()['count']
    pending_leaves = conn.execute('SELECT COUNT(*) as count FROM leave_requests WHERE status = "pending"').fetchone()['count']
    total_documents = conn.execute('SELECT COUNT(*) as count FROM documents').fetchone()['count']
    
    # إجمالي الرواتب
    total_salary_amount = conn.execute('SELECT SUM(net_salary) as total FROM salaries').fetchone()['total'] or 0
    
    # عدد الموظفين حسب القسم
    dept_stats = conn.execute('''
        SELECT department, COUNT(*) as count 
        FROM employees 
        GROUP BY department
    ''').fetchall()
    
    pass # conn.close() removed to prevent leak in Flask g
    
    return jsonify({
        'total_employees': total_employees,
        'total_salaries': total_salaries,
        'pending_leaves': pending_leaves,
        'total_documents': total_documents,
        'total_salary_amount': total_salary_amount,
        'department_stats': [dict(row) for row in dept_stats]
    })

@main_bp.route('/api/recent-activities')
@login_required
def api_recent_activities():
    conn = get_db_connection()
    
    # آخر الموظفين المضافين
    recent_employees = conn.execute('''
        SELECT name, arabic_name, employee_number, department, created_at 
        FROM employees 
        ORDER BY created_at DESC 
        LIMIT 5
    ''').fetchall()
    
    # آخر الرواتب المسجلة
    recent_salaries = conn.execute('''
        SELECT s.month, s.year, s.net_salary, e.name, e.arabic_name 
        FROM salaries s 
        JOIN employees e ON s.employee_id = e.id 
        ORDER BY s.id DESC 
        LIMIT 5
    ''').fetchall()
    
    # آخر طلبات الإجازات
    recent_leaves = conn.execute('''
        SELECT lr.start_date, lr.days_count, e.name, e.arabic_name, lt.name as leave_type 
        FROM leave_requests lr 
        JOIN employees e ON lr.employee_id = e.id 
        JOIN leave_types lt ON lr.leave_type_id = lt.id 
        ORDER BY lr.created_at DESC 
        LIMIT 5
    ''').fetchall()
    
    pass # conn.close() removed to prevent leak in Flask g
    
    return jsonify({
        'recent_employees': [dict(row) for row in recent_employees],
        'recent_salaries': [dict(row) for row in recent_salaries],
        'recent_leaves': [dict(row) for row in recent_leaves]
    })
