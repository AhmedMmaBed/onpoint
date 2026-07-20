from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_babel import _
from datetime import datetime
from utils.db import get_db_connection
from utils.db import get_db_connection
from utils.auth import login_required, get_allowed_department_name
from utils.rbac import require_permission
from utils.settings_utils import get_salary_settings_v2
from utils.salary_utils import calculate_salary_for_employee, calculate_leave_deductions_v2, calculate_attendance_allowance_v2
from utils.leave_policy_utils import process_holiday_work
from datetime import date
import calendar

salary_bp = Blueprint('salary', __name__)

@salary_bp.route('/salaries')
@login_required
@require_permission('salary.view')
def salaries():
    conn = get_db_connection()
    allowed_dept = get_allowed_department_name()
    
    # Base queries
    sal_query = '''
        SELECT s.*, e.name, e.arabic_name, e.employee_number, s.is_locked
        FROM salaries s 
        JOIN employees e ON s.employee_id = e.id 
    '''
    sal_params = []
    
    emp_query = 'SELECT id, name, arabic_name, employee_number FROM employees WHERE is_active=1'
    emp_params = []
    
    # Apply scoping
    if allowed_dept:
        sal_query += ' WHERE e.department = ?'
        sal_params.append(allowed_dept)
        emp_query += ' AND department = ?'
        emp_params.append(allowed_dept)
        
    sal_query += ' ORDER BY s.year DESC, s.month DESC, e.name'
    
    salaries = conn.execute(sal_query, sal_params).fetchall()
    employees = conn.execute(emp_query, emp_params).fetchall()
    
    pass # conn.close() removed to prevent leak in Flask g
    return render_template('salaries.html', salaries=salaries, employees=employees)

@salary_bp.route('/salaries/add', methods=['POST'])
@login_required
@require_permission('salary.calculate')
def add_salary():
    try:
        employee_id = request.form['employee_id']
        month = request.form['month']
        year = request.form['year']
        base_salary = float(request.form['base_salary'])
        allowances = float(request.form['allowances'])
        deductions = float(request.form['deductions'])
        payment_date = request.form['payment_date']
        
        net_salary = base_salary + allowances - deductions
        
        conn = get_db_connection()
        conn.execute('''
            INSERT INTO salaries (employee_id, month, year, base_salary, allowances, deductions, net_salary, payment_date)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (employee_id, month, year, base_salary, allowances, deductions, net_salary, payment_date))
        conn.commit()
        pass # conn.close() removed to prevent leak in Flask g
        
        flash(_('msg.salary_added'), 'success')
    except Exception as e:
        flash(_('error.salary_add_failed').format(e), 'error')
        
    return redirect(url_for('salary.salaries'))

@salary_bp.route('/salaries/add_from_report', methods=['POST'])
@login_required
@require_permission('salary.calculate')
def add_salary_from_report():
    try:
        employee_id = request.form['employee_id']
        month = request.form['month']
        year = request.form['year']
        base_salary = float(request.form['base_salary'])
        
        # استلام القيم المحسوبة من النموذج
        allowances = float(request.form['allowances'])
        deductions = float(request.form['deductions'])
        net_salary = float(request.form['net_salary'])
        is_locked = int(request.form.get('is_locked', 0))
        
        notes = f"""
        تفاصيل الراتب لشهر {month}/{year}:
        - الراتب الأساسي: {base_salary}
        - البدلات: {allowances}
        - الخصومات: {deductions}
        - الصافي: {net_salary}
        """
        
        conn = get_db_connection()
        
        # التحقق من عدم وجود راتب سابق لنفس الشهر
        existing_salary = conn.execute('''
            SELECT id FROM salaries 
            WHERE employee_id = ? AND month = ? AND year = ?
        ''', (employee_id, month, year)).fetchone()
        
        if existing_salary:
            # تحديث الراتب الموجود
            conn.execute('''
                UPDATE salaries 
                SET base_salary = ?, allowances = ?, deductions = ?, net_salary = ?, 
                    payment_date = DATE('now'), notes = ?, is_locked = ?
                WHERE id = ?
            ''', (base_salary, allowances, deductions, net_salary, notes, is_locked, existing_salary['id']))
            salary_id = existing_salary['id']
            msg = _('msg.salary_updated')
        else:
            # إضافة راتب جديد
            cursor = conn.execute('''
                INSERT INTO salaries (employee_id, month, year, base_salary, allowances, deductions, net_salary, payment_date, notes, is_locked)
                VALUES (?, ?, ?, ?, ?, ?, ?, DATE('now'), ?, ?)
            ''', (employee_id, month, year, base_salary, allowances, deductions, net_salary, notes, is_locked))
            salary_id = cursor.lastrowid
            msg = _('msg.salary_approved')
        
        # --- Snapshot Logic: Save Leave Details & Comp Days ---
        if salary_id:
            # 1. Re-calculate details to ensure accuracy for snapshot
            # Need daily salary
            days_in_month = calendar.monthrange(int(year), int(month))[1]
            daily_salary = base_salary / days_in_month if days_in_month > 0 else 0
            
            # Get Shift info for hourly salary
            emp = conn.execute("SELECT shift_type, hours_per_day FROM employees LEFT JOIN shift_types ON employees.shift_type = shift_types.name WHERE employees.id = ?", (employee_id,)).fetchone()
            hours_per_day = emp['hours_per_day'] if emp and emp['hours_per_day'] else 8
            hourly_salary = daily_salary / hours_per_day if hours_per_day > 0 else 0
            
            salary_settings = get_salary_settings_v2(conn)

            # Recalculate Deductions (Tiered)
            deduction_res = calculate_leave_deductions_v2(conn, employee_id, int(month), int(year), daily_salary, 0)
            
            # Clear old snapshots for this salary if any (in case of update)
            conn.execute("DELETE FROM salary_leave_details WHERE salary_id = ?", (salary_id,))
            
            for d in deduction_res['details']:
                # tier_percentage = pay_percentage (stored in details)
                pay_pct = d.get('pay_percentage', 0.0) 
                # If pay_percentage missing (legacy), derive from is_paid? No, new logic provides it.
                if 'pay_percentage' not in d:
                     pay_pct = 1.0 if d.get('is_paid') else 0.0
                     
                conn.execute('''
                    INSERT INTO salary_leave_details (salary_id, leave_type_id, days_count, tier_percentage, deducted_amount)
                    VALUES (?, ?, ?, ?, ?)
                ''', (salary_id, d.get('leave_type_id', 0), d['days'], pay_pct, d['deduction_amount']))

            # Recalculate Allowances (Comp Days)
            allowance_res = calculate_attendance_allowance_v2(conn, employee_id, int(month), int(year), hourly_salary, salary_settings)
            
            # Save Comp Days
            if 'holiday_work_dates' in allowance_res:
                for h_date in allowance_res['holiday_work_dates']:
                    # Check if already credited
                    exists = conn.execute("SELECT id FROM employee_comp_days WHERE employee_id = ? AND date_earned = ?", (employee_id, h_date)).fetchone()
                    if not exists:
                        process_holiday_work(conn, employee_id, h_date)

        conn.commit()
        pass # conn.close() removed to prevent leak in Flask g
        
        return jsonify({'success': True, 'message': msg})
        
    except Exception as e:
        return jsonify({'success': False, 'message': _('error.generic_with_msg').format(str(e))})

@salary_bp.route('/shift_types')
@login_required
@require_permission('salary.settings')
def shift_types():
    conn = get_db_connection()
    shift_types_rows = conn.execute('SELECT * FROM shift_types').fetchall()
    shift_types = [dict(row) for row in shift_types_rows]
    pass # conn.close() removed to prevent leak in Flask g
    return render_template('shift_types.html', shift_types=shift_types)

@salary_bp.route('/shift_types/add', methods=['POST'])
@login_required
def add_shift_type():
    try:
        name = request.form['name']
        start_time = request.form['start_time']
        end_time = request.form['end_time']
        
        # حساب عدد الساعات تلقائياً
        try:
            from datetime import datetime
            fmt = '%H:%M'
            t1 = datetime.strptime(start_time, fmt)
            t2 = datetime.strptime(end_time, fmt)
            # إذا كان وقت النهاية أصغر من البداية، يعني دخلنا في اليوم التالي
            if t2 < t1:
                from datetime import timedelta
                t2 += timedelta(days=1)
                
            hours_diff = (t2 - t1).total_seconds() / 3600
            hours_per_day = round(hours_diff, 2)
        except Exception as e:
            print(f"Error calculating hours: {e}")
            hours_per_day = 8 # افتراضي
        
        # السماح للمستخدم بتعديل الساعات يدوياً إذا رغب
        if 'hours_per_day' in request.form and request.form['hours_per_day']:
            hours_per_day = float(request.form['hours_per_day'])
            
        description = request.form.get('description', '')
        
        conn = get_db_connection()
        conn.execute('''
            INSERT INTO shift_types (name, start_time, end_time, hours_per_day, description)
            VALUES (?, ?, ?, ?, ?)
        ''', (name, start_time, end_time, hours_per_day, description))
        conn.commit()
        pass # conn.close() removed to prevent leak in Flask g
        
        flash('تم إضافة نوع الشفت بنجاح', 'success')
    except Exception as e:
        flash(f'خطأ: {e}', 'error')
        
    return redirect(url_for('salary.shift_types'))

@salary_bp.route('/shift_types/edit', methods=['POST'])
@login_required
def edit_shift_type():
    try:
        shift_id = request.form['shift_id']
        name = request.form['name']
        start_time = request.form['start_time']
        end_time = request.form['end_time']
        
        hours_per_day = 8
        # حساب عدد الساعات تلقائياً
        try:
            from datetime import datetime, timedelta
            fmt = '%H:%M'
            t1 = datetime.strptime(start_time, fmt)
            t2 = datetime.strptime(end_time, fmt)
            if t2 < t1:
                t2 += timedelta(days=1)
            hours_per_day = round((t2 - t1).total_seconds() / 3600, 2)
        except Exception as e:
            print(f"Error calculating hours: {e}")

        # السماح للمستخدم بتعديل الساعات يدوياً إذا رغب
        if request.form.get('hours_per_day'):
             hours_per_day = float(request.form['hours_per_day'])
             
        description = request.form.get('description', '')
        
        conn = get_db_connection()
        conn.execute('''
            UPDATE shift_types 
            SET name=?, start_time=?, end_time=?, hours_per_day=?, description=?
            WHERE id=?
        ''', (name, start_time, end_time, hours_per_day, description, shift_id))
        conn.commit()
        pass # conn.close() removed to prevent leak in Flask g
        flash('تم تعديل الشفت بنجاح', 'success')
    except Exception as e:
        flash(f'خطأ في التعديل: {e}', 'error')
        
    return redirect(url_for('salary.shift_types'))

@salary_bp.route('/salary_settings_v2', methods=['GET', 'POST'])
@login_required
@require_permission('salary.settings')
def salary_settings_v2_route():
    conn = get_db_connection()
    
    if request.method == 'POST':
        try:
            # قائمة الإعدادات المتوقعة
            settings_keys = [
                'currency_symbol', 'currency_position', 
                'rounding_internal_decimals', 'rounding_display_decimals',
                'grace_early_minutes', 'grace_late_minutes',
                'late_arrival_policy',
                'overtime_round_to_minutes', 'overtime_cap_monthly_hours',
                'weekday_ot_multiplier', 'weekend_ot_multiplier', 'holiday_ot_multiplier',
                'max_monthly_ot_hours',
                'early_arrival_bonus', 'late_departure_bonus', 'overtime_hour_rate',
                # Early Departure Settings
                'early_departure_grace_minutes',
                'early_departure_policy',
                'missing_punch_policy', 'missing_punch_penalty_1', 'missing_punch_penalty_2', 'missing_punch_penalty_3'
            ]
            
            for key in settings_keys:
                value = request.form.get(key)
                if value is not None:
                    conn.execute('''
                        INSERT OR REPLACE INTO salary_settings_v2 (setting_name, setting_value)
                        VALUES (?, ?)
                    ''', (key, value))
            
            conn.commit()
            flash('تم حفظ إعدادات الرواتب بنجاح', 'success')
            
        except Exception as e:
            flash(f'حدث خطأ أثناء الحفظ: {e}', 'error')
            
        finally:
            pass # conn.close() removed to prevent leak in Flask g
            return redirect(url_for('salary.salary_settings_v2_route'))
    
    # GET request
    settings = get_salary_settings_v2(conn)
    pass # conn.close() removed to prevent leak in Flask g
    
    return render_template('salary_settings_v2.html', settings=settings)
