import sqlite3
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from datetime import datetime
from utils.db import get_db_connection
from utils.auth import login_required
from utils.rbac import require_permission

eos_bp = Blueprint('eos', __name__)

def calculate_kuwaiti_eos(salary, hire_date_str, termination_date_str, reason):
    try:
        hire_date = datetime.strptime(hire_date_str, '%Y-%m-%d')
        termination_date = datetime.strptime(termination_date_str, '%Y-%m-%d')
    except Exception as e:
        return 0, 0
        
    days_worked = (termination_date - hire_date).days
    if days_worked <= 0:
        return 0, 0
        
    years_worked = days_worked / 365.25
    
    # Kuwait EOS: 15 days for first 5 years, 30 days after
    if years_worked <= 5:
        eos_reward = (salary / 2) * years_worked
    else:
        eos_reward = ((salary / 2) * 5) + (salary * (years_worked - 5))
        
    # Max cap 18 months
    if eos_reward > salary * 18:
        eos_reward = salary * 18
        
    # Resignation multipliers
    if reason == 'resignation':
        if years_worked < 3:
            eos_reward = 0
        elif 3 <= years_worked < 5:
            eos_reward = eos_reward * 0.5
        elif 5 <= years_worked < 10:
            eos_reward = eos_reward * (2.0 / 3.0)
            
    return round(eos_reward, 3), round(years_worked, 2)

@eos_bp.route('/eos/terminate', methods=['GET', 'POST'])
@login_required
@require_permission('salary.calculate')
def terminate_employee():
    conn = get_db_connection()
    if request.method == 'POST':
        employee_id = request.form.get('employee_id')
        termination_date = request.form.get('termination_date')
        reason = request.form.get('reason')
        notes = request.form.get('notes')
        
        emp = conn.execute("SELECT * FROM employees WHERE id = ?", (employee_id,)).fetchone()
        if not emp:
            flash("الموظف غير موجود", "danger")
            return redirect(url_for('eos.terminate_employee'))
            
        reward, years = calculate_kuwaiti_eos(emp['salary'], emp['hire_date'], termination_date, reason)
        
        # In a real scenario we might allow manual override of reward_amount, but let's stick to auto-calc for now
        manual_reward = request.form.get('reward_amount')
        if manual_reward:
            try:
                reward = float(manual_reward)
            except:
                pass
                
        # Insert EOS record
        conn.execute('''
            INSERT INTO end_of_service_records 
            (employee_id, termination_date, reason, years_of_service, reward_amount, net_payout, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (employee_id, termination_date, reason, years, reward, reward, notes))
        
        # Update Employee status
        conn.execute("UPDATE employees SET is_active = 0, end_of_service_date = ? WHERE id = ?", (termination_date, employee_id))
        conn.commit()
        pass # conn.close() removed to prevent leak in Flask g
        
        flash("تم إنهاء خدمة الموظف بنجاح وحفظ التسوية المالية.", "success")
        return redirect(url_for('eos.list_eos'))
        
    # GET Request
    employees = conn.execute("SELECT * FROM employees WHERE is_active = 1").fetchall()
    pass # conn.close() removed to prevent leak in Flask g
    return render_template('eos/terminate.html', employees=employees)

@eos_bp.route('/api/eos/calculate')
@login_required
@require_permission('salary.calculate')
def api_calculate_eos():
    emp_id = request.args.get('employee_id')
    term_date = request.args.get('termination_date')
    reason = request.args.get('reason')
    
    if not emp_id or not term_date or not reason:
        return jsonify({"error": "Missing parameters"}), 400
        
    conn = get_db_connection()
    emp = conn.execute("SELECT salary, hire_date FROM employees WHERE id = ?", (emp_id,)).fetchone()
    pass # conn.close() removed to prevent leak in Flask g
    
    if not emp:
        return jsonify({"error": "Employee not found"}), 404
        
    reward, years = calculate_kuwaiti_eos(emp['salary'], emp['hire_date'], term_date, reason)
    
    return jsonify({
        "years_worked": years,
        "reward_amount": reward,
        "hire_date": emp['hire_date']
    })

@eos_bp.route('/eos/list')
@login_required
@require_permission('salary.view')
def list_eos():
    conn = get_db_connection()
    records = conn.execute('''
        SELECT eos.*, e.name, e.employee_number, e.department 
        FROM end_of_service_records eos
        JOIN employees e ON eos.employee_id = e.id
        ORDER BY eos.termination_date DESC
    ''').fetchall()
    pass # conn.close() removed to prevent leak in Flask g
    return render_template('eos/list.html', records=records)
