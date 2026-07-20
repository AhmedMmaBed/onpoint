from flask import Blueprint, render_template, request, redirect, url_for, flash, send_file, jsonify
import sqlite3
import pandas as pd
import io
import openpyxl
from utils.db import get_db_connection
from utils.auth import login_required, get_allowed_department_name
from utils.rbac import require_permission
from utils.common import allowed_file
from utils.fingerprint_utils import queue_adms_user_update, queue_adms_user_delete

employee_bp = Blueprint('employee', __name__)

@employee_bp.route('/employees')
@login_required
@require_permission('employee.view')
def employees():
    # Render template immediately (Lazy Loading)
    return render_template('employees.html')

@employee_bp.route('/api/employees')
@login_required
@require_permission('employee.view')
def get_employees_api():
    try:
        conn = get_db_connection()
        allowed_dept = get_allowed_department_name()
        query = '''
            SELECT e.*, m.name as manager_name 
            FROM employees e
            LEFT JOIN employees m ON e.manager_id = m.id
        '''
        params = []
        if allowed_dept:
            query += ' WHERE e.department = ?'
            params.append(allowed_dept)
        query += ' ORDER BY e.created_at DESC'
        
        employees = conn.execute(query, params).fetchall()
        
        # Convert rows to dict list
        employees_list = []
        for emp in employees:
            employees_list.append({
                'id': emp['id'],
                'employee_number': emp['employee_number'],
                'name': emp['name'],
                'email': emp['email'],
                'phone': emp['phone'],
                'department': emp['department'],
                'position': emp['position'],
                'hire_date': emp['hire_date'],
                'salary': emp['salary'],
                'cost_center': emp['cost_center'],
                'shift_type': emp['shift_type'],
                'arabic_name': emp['arabic_name'] if 'arabic_name' in emp.keys() else '',
                'manager_id': emp['manager_id'],
                'manager_name': emp['manager_name']
            })
            
        pass # conn.close() removed to prevent leak in Flask g
        return jsonify({'success': True, 'employees': employees_list})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500

@employee_bp.route('/employees/add', methods=['GET', 'POST'])
@login_required
@require_permission('employee.create')
def add_employee():
    conn = get_db_connection()
    if request.method == 'POST':
        try:
            # Required fields validation
            name = request.form.get('name', '').strip()
            employee_number = request.form.get('employee_number', '').strip()
            
            allowed_dept = get_allowed_department_name()
            if allowed_dept:
                department = allowed_dept
            else:
                department = request.form.get('department', '').strip()
                
            position = request.form.get('position', '').strip()
            hire_date = request.form.get('hire_date', '').strip()
            salary_raw = request.form.get('salary', '0').strip()

            if not name or not employee_number or not department or not position:
                flash('يرجى ملء جميع الحقول الإجبارية (الاسم، الرقم الوظيفي، القسم، المنصب)', 'error')
                return redirect(url_for('employee.add_employee'))

            try:
                salary = float(salary_raw) if salary_raw else 0.0
            except ValueError:
                flash('الراتب يجب أن يكون رقماً صحيحاً', 'error')
                return redirect(url_for('employee.add_employee'))

            cost_center = (request.form.get('cost_center') or '').strip()
            phone = (request.form.get('phone') or '').strip()
            email = (request.form.get('email') or '').strip()
            address = (request.form.get('address') or '').strip()
            arabic_name = (request.form.get('arabic_name') or '').strip()
            shift_type = request.form.get('shift_type', 'صباحي')
            is_active = int(request.form.get('is_active', 1))
            
            # New 35 Fields
            national_id = request.form.get('national_id', '').strip()
            national_id_issue_date = request.form.get('national_id_issue_date', '').strip() or None
            national_id_expiry_date = request.form.get('national_id_expiry_date', '').strip() or None
            national_id_place = request.form.get('national_id_place', '').strip()
            passport_number = request.form.get('passport_number', '').strip()
            passport_expiry_date = request.form.get('passport_expiry_date', '').strip() or None
            dob = request.form.get('dob', '').strip() or None
            pob = request.form.get('pob', '').strip()
            nationality = request.form.get('nationality', '').strip()
            religion = request.form.get('religion', '').strip()
            gender = request.form.get('gender', '').strip()
            marital_status = request.form.get('marital_status', '').strip()
            military_status = request.form.get('military_status', '').strip()
            work_email = request.form.get('work_email', '').strip()
            work_phone = request.form.get('work_phone', '').strip()
            work_ext = request.form.get('work_ext', '').strip()
            emergency_contact_name = request.form.get('emergency_contact_name', '').strip()
            emergency_contact_relation = request.form.get('emergency_contact_relation', '').strip()
            emergency_contact_phone = request.form.get('emergency_contact_phone', '').strip()
            contract_start_date = request.form.get('contract_start_date', '').strip() or None
            contract_end_date = request.form.get('contract_end_date', '').strip() or None
            contract_type = request.form.get('contract_type', '').strip()
            employment_status = request.form.get('employment_status', '').strip()
            manager_id_raw = request.form.get('manager_id', '').strip()
            manager_id = int(manager_id_raw) if manager_id_raw else None
            grade_level = request.form.get('grade_level', '').strip()
            branch_location = request.form.get('branch_location', '').strip()
            bank_name = request.form.get('bank_name', '').strip()
            bank_account_number = request.form.get('bank_account_number', '').strip()
            bank_iban = request.form.get('bank_iban', '').strip()
            bank_swift = request.form.get('bank_swift', '').strip()
            social_security_number = request.form.get('social_security_number', '').strip()
            tax_id = request.form.get('tax_id', '').strip()
            education_level = request.form.get('education_level', '').strip()
            university = request.form.get('university', '').strip()
            graduation_year_raw = request.form.get('graduation_year', '').strip()
            graduation_year = int(graduation_year_raw) if graduation_year_raw else None
            
            shift_data = conn.execute('SELECT start_time, end_time FROM shift_types WHERE name = ?', (shift_type,)).fetchone()
            
            if shift_data:
                default_start_time = shift_data[0]
                default_end_time = shift_data[1]
            else:
                default_start_time = (request.form.get('default_start_time') or '08:00').strip()
                default_end_time = (request.form.get('default_end_time') or '16:00').strip()
            
            try:
                weekly_leave_days = int(request.form.get('weekly_leave_days', 0))
                weekly_leave_start = int(request.form.get('weekly_leave_start', 5))
            except ValueError:
                weekly_leave_days = 0
                weekly_leave_start = 5
            
            weekly_leave_checkboxes = request.form.getlist('weekly_leave_days_checkboxes')
            weekly_leave_selected_days = ""
            
            if weekly_leave_checkboxes:
                try:
                    selected_days = sorted([int(day) for day in weekly_leave_checkboxes])
                    if selected_days:
                        weekly_leave_days = len(selected_days)
                        weekly_leave_start = selected_days[0]
                        weekly_leave_selected_days = ",".join(map(str, selected_days))
                except ValueError:
                    pass
            elif weekly_leave_days > 0:
                 if weekly_leave_days == 2:
                     weekly_leave_selected_days = "5,6"
                 elif weekly_leave_days == 1:
                     weekly_leave_selected_days = "5"
                 else:
                     weekly_leave_selected_days = "5,6"
            
            try:
                previous_leave_balance = float(request.form.get('previous_leave_balance', 0))
            except ValueError:
                previous_leave_balance = 0.0
            
            # بيانات البصمة
            card_number = (request.form.get('card_number') or '').strip()
            try:
                privilege = int(request.form.get('privilege', 0))
            except ValueError:
                privilege = 0
            password = (request.form.get('password') or '').strip()
            group_id = (request.form.get('group_id') or '').strip()
            
            conn.execute('''
                INSERT INTO employees (
                    name, employee_number, department, position, hire_date, salary, cost_center, phone, email, address, arabic_name,
                    default_start_time, default_end_time, shift_type, weekly_leave_days, weekly_leave_start, previous_leave_balance,
                    weekly_leave_selected_days, card_number, privilege, password, group_id, is_active,
                    national_id, national_id_issue_date, national_id_expiry_date, national_id_place, passport_number, passport_expiry_date,
                    dob, pob, nationality, religion, gender, marital_status, military_status, work_email, work_phone, work_ext,
                    emergency_contact_name, emergency_contact_relation, emergency_contact_phone, contract_start_date, contract_end_date,
                    contract_type, employment_status, manager_id, grade_level, branch_location, bank_name, bank_account_number,
                    bank_iban, bank_swift, social_security_number, tax_id, education_level, university, graduation_year
                ) VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?, ?
                )
            ''', (
                name, employee_number, department, position, hire_date, salary, cost_center, phone, email, address, arabic_name,
                default_start_time, default_end_time, shift_type, weekly_leave_days, weekly_leave_start, previous_leave_balance,
                weekly_leave_selected_days, card_number, privilege, password, group_id, is_active,
                national_id, national_id_issue_date, national_id_expiry_date, national_id_place, passport_number, passport_expiry_date,
                dob, pob, nationality, religion, gender, marital_status, military_status, work_email, work_phone, work_ext,
                emergency_contact_name, emergency_contact_relation, emergency_contact_phone, contract_start_date, contract_end_date,
                contract_type, employment_status, manager_id, grade_level, branch_location, bank_name, bank_account_number,
                bank_iban, bank_swift, social_security_number, tax_id, education_level, university, graduation_year
            ))
            
            employee_id = conn.execute('SELECT last_insert_rowid()').fetchone()[0]

            # ADMS SYNC
            if is_active == 1:
                employee_data = {
                    'employee_number': employee_number,
                    'name': name,
                    'card_number': card_number,
                    'privilege': privilege,
                    'password': password,
                    'group_id': group_id
                }
                queue_adms_user_update(employee_data)
            
            conn.commit()
            flash('تم إضافة الموظف بنجاح', 'success')
            return redirect(url_for('employee.employees'))
        except Exception as e:
            if 'UNIQUE constraint failed' in str(e):
                flash('رقم الموظف موجود مسبقاً', 'error')
            else:
                flash(f'حدث خطأ أثناء الإضافة: {str(e)}', 'error')
            conn.rollback()

    shift_types = conn.execute('SELECT * FROM shift_types WHERE is_active = 1 ORDER BY name').fetchall()
    managers = conn.execute('SELECT id, name, employee_number FROM employees WHERE is_active = 1 ORDER BY name').fetchall()
    departments = conn.execute('''
        SELECT name FROM departments_master 
        UNION 
        SELECT DISTINCT department as name FROM employees WHERE department IS NOT NULL AND department != '' 
        ORDER BY name
    ''').fetchall()
    positions = conn.execute('''
        SELECT name FROM positions_master 
        UNION 
        SELECT DISTINCT position as name FROM employees WHERE position IS NOT NULL AND position != '' 
        ORDER BY name
    ''').fetchall()
    pass # conn.close() removed to prevent leak in Flask g
    return render_template('add_employee.html', shift_types=shift_types, managers=managers, departments=departments, positions=positions)

@employee_bp.route('/employees/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@require_permission('employee.edit')
def edit_employee(id):
    conn = get_db_connection()
    employee = conn.execute('SELECT * FROM employees WHERE id = ?', (id,)).fetchone()
    if not employee:
        flash('الموظف غير موجود', 'error')
        pass # conn.close() removed to prevent leak in Flask g
        return redirect(url_for('employee.employees'))

    if request.method == 'POST':
        try:
            name = request.form.get('name', '').strip()
            employee_number = request.form.get('employee_number', '').strip()
            
            allowed_dept = get_allowed_department_name()
            if allowed_dept:
                department = allowed_dept
            else:
                department = request.form.get('department', '').strip()
                
            position = request.form.get('position', '').strip()
            hire_date = request.form.get('hire_date', '').strip()
            salary_raw = request.form.get('salary', '0').strip()

            if not name or not employee_number or not department or not position:
                flash('يرجى ملء جميع الحقول الإجبارية (الاسم، الرقم الوظيفي، القسم، المنصب)', 'error')
                return redirect(url_for('employee.add_employee'))

            try:
                salary = float(salary_raw) if salary_raw else 0.0
            except ValueError:
                flash('الراتب يجب أن يكون رقماً صحيحاً', 'error')
                return redirect(url_for('employee.add_employee'))

            cost_center = (request.form.get('cost_center') or '').strip()
            phone = (request.form.get('phone') or '').strip()
            email = (request.form.get('email') or '').strip()
            address = (request.form.get('address') or '').strip()
            arabic_name = (request.form.get('arabic_name') or '').strip()
            shift_type = request.form.get('shift_type', 'صباحي')
            is_active = int(request.form.get('is_active', 1))
            
            # New 35 Fields
            national_id = request.form.get('national_id', '').strip()
            national_id_issue_date = request.form.get('national_id_issue_date', '').strip() or None
            national_id_expiry_date = request.form.get('national_id_expiry_date', '').strip() or None
            national_id_place = request.form.get('national_id_place', '').strip()
            passport_number = request.form.get('passport_number', '').strip()
            passport_expiry_date = request.form.get('passport_expiry_date', '').strip() or None
            dob = request.form.get('dob', '').strip() or None
            pob = request.form.get('pob', '').strip()
            nationality = request.form.get('nationality', '').strip()
            religion = request.form.get('religion', '').strip()
            gender = request.form.get('gender', '').strip()
            marital_status = request.form.get('marital_status', '').strip()
            military_status = request.form.get('military_status', '').strip()
            work_email = request.form.get('work_email', '').strip()
            work_phone = request.form.get('work_phone', '').strip()
            work_ext = request.form.get('work_ext', '').strip()
            emergency_contact_name = request.form.get('emergency_contact_name', '').strip()
            emergency_contact_relation = request.form.get('emergency_contact_relation', '').strip()
            emergency_contact_phone = request.form.get('emergency_contact_phone', '').strip()
            contract_start_date = request.form.get('contract_start_date', '').strip() or None
            contract_end_date = request.form.get('contract_end_date', '').strip() or None
            contract_type = request.form.get('contract_type', '').strip()
            employment_status = request.form.get('employment_status', '').strip()
            manager_id_raw = request.form.get('manager_id', '').strip()
            manager_id = int(manager_id_raw) if manager_id_raw else None
            grade_level = request.form.get('grade_level', '').strip()
            branch_location = request.form.get('branch_location', '').strip()
            bank_name = request.form.get('bank_name', '').strip()
            bank_account_number = request.form.get('bank_account_number', '').strip()
            bank_iban = request.form.get('bank_iban', '').strip()
            bank_swift = request.form.get('bank_swift', '').strip()
            social_security_number = request.form.get('social_security_number', '').strip()
            tax_id = request.form.get('tax_id', '').strip()
            education_level = request.form.get('education_level', '').strip()
            university = request.form.get('university', '').strip()
            graduation_year_raw = request.form.get('graduation_year', '').strip()
            graduation_year = int(graduation_year_raw) if graduation_year_raw else None
            
            shift_data = conn.execute('SELECT start_time, end_time FROM shift_types WHERE name = ?', (shift_type,)).fetchone()
            
            if shift_data:
                default_start_time = shift_data[0]
                default_end_time = shift_data[1]
            else:
                default_start_time = (request.form.get('default_start_time') or '08:00').strip()
                default_end_time = (request.form.get('default_end_time') or '16:00').strip()
            
            try:
                weekly_leave_days = int(request.form.get('weekly_leave_days', 0))
                weekly_leave_start = int(request.form.get('weekly_leave_start', 5))
            except ValueError:
                weekly_leave_days = 0
                weekly_leave_start = 5
            
            weekly_leave_checkboxes = request.form.getlist('weekly_leave_days_checkboxes')
            weekly_leave_selected_days = ""
            
            if weekly_leave_checkboxes:
                try:
                    selected_days = sorted([int(day) for day in weekly_leave_checkboxes])
                    if selected_days:
                        weekly_leave_days = len(selected_days)
                        weekly_leave_start = selected_days[0]
                        weekly_leave_selected_days = ",".join(map(str, selected_days))
                except ValueError:
                    pass
            elif weekly_leave_days > 0:
                 if weekly_leave_days == 2:
                     weekly_leave_selected_days = "5,6"
                 elif weekly_leave_days == 1:
                     weekly_leave_selected_days = "5"
                 else:
                     weekly_leave_selected_days = "5,6"
            
            try:
                previous_leave_balance = float(request.form.get('previous_leave_balance', 0))
            except ValueError:
                previous_leave_balance = 0.0
            
            # بيانات البصمة
            card_number = (request.form.get('card_number') or '').strip()
            try:
                privilege = int(request.form.get('privilege', 0))
            except ValueError:
                privilege = 0
            password = (request.form.get('password') or '').strip()
            group_id = (request.form.get('group_id') or '').strip()
            
            conn.execute('''
                UPDATE employees SET 
                    name=?, department=?, position=?, hire_date=?, salary=?, cost_center=?, phone=?, email=?, address=?, arabic_name=?, 
                    default_start_time=?, default_end_time=?, shift_type=?, weekly_leave_days=?, weekly_leave_start=?, previous_leave_balance=?, 
                    weekly_leave_selected_days=?, card_number=?, privilege=?, password=?, group_id=?, is_active=?,
                    national_id=?, national_id_issue_date=?, national_id_expiry_date=?, national_id_place=?, passport_number=?, passport_expiry_date=?,
                    dob=?, pob=?, nationality=?, religion=?, gender=?, marital_status=?, military_status=?, work_email=?, work_phone=?, work_ext=?,
                    emergency_contact_name=?, emergency_contact_relation=?, emergency_contact_phone=?, contract_start_date=?, contract_end_date=?,
                    contract_type=?, employment_status=?, manager_id=?, grade_level=?, branch_location=?, bank_name=?, bank_account_number=?,
                    bank_iban=?, bank_swift=?, social_security_number=?, tax_id=?, education_level=?, university=?, graduation_year=?
                WHERE id=?
            ''', (
                name, department, position, hire_date, salary, cost_center, phone, email, address, arabic_name, 
                default_start_time, default_end_time, shift_type, weekly_leave_days, weekly_leave_start, previous_leave_balance, 
                weekly_leave_selected_days, card_number, privilege, password, group_id, is_active,
                national_id, national_id_issue_date, national_id_expiry_date, national_id_place, passport_number, passport_expiry_date,
                dob, pob, nationality, religion, gender, marital_status, military_status, work_email, work_phone, work_ext,
                emergency_contact_name, emergency_contact_relation, emergency_contact_phone, contract_start_date, contract_end_date,
                contract_type, employment_status, manager_id, grade_level, branch_location, bank_name, bank_account_number,
                bank_iban, bank_swift, social_security_number, tax_id, education_level, university, graduation_year,
                id
            ))
            conn.commit()
            
            # ADMS SYNC
            if is_active == 1:
                # Update/Add on device
                employee_data = {
                    'employee_number': employee['employee_number'],
                    'name': name,
                    'card_number': card_number,
                    'privilege': privilege,
                    'password': password,
                    'group_id': group_id
                }
                queue_adms_user_update(employee_data)
            else:
                # If changed to inactive, delete from device
                queue_adms_user_delete(employee['employee_number'])

            flash('تم تحديث بيانات الموظف بنجاح', 'success')
            pass # conn.close() removed to prevent leak in Flask g
            return redirect(url_for('employee.employees'))
        except Exception as e:
            conn.rollback()
            print(f"Error updating employee {id}: {e}")
            flash(f'حدث خطأ أثناء التحديث: {str(e)}', 'error')
    
    shift_types = conn.execute('SELECT * FROM shift_types WHERE is_active = 1 ORDER BY name').fetchall()
    
    # جلب بيانات البصمة والوجه والصورة
    emp_number = employee['employee_number']
    fingerprints_count = conn.execute('SELECT COUNT(*) FROM fingerprint_templates WHERE pin = ?', (emp_number,)).fetchone()[0]
    
    has_face = conn.execute('SELECT COUNT(*) FROM fingerprint_faces WHERE pin = ?', (emp_number,)).fetchone()[0] > 0
    
    photo_record = conn.execute('SELECT photo_data FROM user_photos WHERE pin = ?', (emp_number,)).fetchone()
    has_photo = photo_record is not None
    photo_data = photo_record['photo_data'] if photo_record else None
    
    managers = conn.execute('SELECT id, name, employee_number FROM employees WHERE is_active = 1 AND id != ? ORDER BY name', (id,)).fetchall()
    departments = conn.execute('''
        SELECT name FROM departments_master 
        UNION 
        SELECT DISTINCT department as name FROM employees WHERE department IS NOT NULL AND department != '' 
        ORDER BY name
    ''').fetchall()
    positions = conn.execute('''
        SELECT name FROM positions_master 
        UNION 
        SELECT DISTINCT position as name FROM employees WHERE position IS NOT NULL AND position != '' 
        ORDER BY name
    ''').fetchall()
    
    pass # conn.close() removed to prevent leak in Flask g
    return render_template('edit_employee.html', 
                           employee=employee, 
                           shift_types=shift_types,
                           managers=managers,
                           departments=departments,
                           positions=positions,
                           fingerprints_count=fingerprints_count,
                           has_face=has_face,
                           has_photo=has_photo,
                           photo_data=photo_data)

@employee_bp.route('/employees/delete/<int:id>')
@login_required
def delete_employee(id):
    conn = get_db_connection()
    employee = conn.execute('SELECT employee_number FROM employees WHERE id = ?', (id,)).fetchone()
    if employee:
        # Queue deletion for ADMS
        queue_adms_user_delete(employee['employee_number'])
        
        conn.execute('DELETE FROM employees WHERE id = ?', (id,))
        conn.commit()
    pass # conn.close() removed to prevent leak in Flask g
    flash('تم حذف الموظف من النظام بنجاح', 'success')
    return redirect(url_for('employee.employees'))

@employee_bp.route('/employees/delete_all', methods=['POST'])
@login_required
@require_permission('admin.settings')
def delete_all_employees():
    try:
        conn = get_db_connection()
        # Get all PINs before deleting
        employees = conn.execute('SELECT employee_number FROM employees').fetchall()
        for emp in employees:
            queue_adms_user_delete(emp['employee_number'])
            
        conn.execute('DELETE FROM employees')
        conn.execute('DELETE FROM sqlite_sequence WHERE name="employees"')
        conn.commit()
        pass # conn.close() removed to prevent leak in Flask g
        flash('تم حذف جميع الموظفين بنجاح', 'success')
    except Exception as e:
        flash(f'حدث خطأ أثناء الحذف: {str(e)}', 'error')
    return redirect(url_for('employee.employees'))

@employee_bp.route('/employees/import', methods=['GET', 'POST'])
@login_required
def import_employees():
    if request.method == 'POST':
        if 'file' not in request.files:
            flash('لم يتم اختيار ملف', 'error')
            return redirect(request.url)
        
        file = request.files['file']
        if file.filename == '':
            flash('لم يتم اختيار ملف', 'error')
            return redirect(request.url)
        
        if file and allowed_file(file.filename):
            try:
                # قراءة ملف Excel
                df = pd.read_excel(file)
                
                print(f"\n--- Starting Employee Import ---")
                print(f"File: {file.filename}")
                print(f"Columns in file: {df.columns.tolist()}")

                # ذكاء اصطناعي بسيط لتطابق أسماء الأعمدة لمرونة أكبر
                column_mapping = {}
                # تنظيف أسماء الأعمدة من المسافات الزائدة
                df.columns = [str(c).strip() for c in df.columns]
                
                possible_cols = {
                    'name': ['Name', 'الاسم', 'اسم الموظف', 'الاسم الكامل'],
                    'arabic_name': ['Arabic Name', 'الاسم بالعربية', 'الاسم باللغة العربية'],
                    'employee_number': ['Employee Number (Fingerprint ID)', 'Employee Number', 'الرقم الوظيفي', 'رقم البصمة', 'ID'],
                    'department': ['Department', 'القسم'],
                    'position': ['Position', 'المنصب', 'الوظيفة', 'المسمى الوظيفي'],
                    'hire_date': ['Hire Date', 'تاريخ التعيين'],
                    'salary': ['Salary', 'الراتب', 'الراتب الأساسي', 'Total Salary', 'راتب الموظف'],
                    'cost_center': ['Cost Center', 'مركز التكلفة'],
                    'phone': ['Phone', 'الهاتف', 'رقم الهاتف'],
                    'email': ['Email', 'البريد', 'البريد الإلكتروني'],
                    'address': ['Address', 'العنوان'],
                    'shift_name': ['Shift Name', 'نوع الشفت', 'نوع المناوبة'],
                    'shift_start': ['Shift Start Time', 'وقت البداية'],
                    'shift_end': ['Shift End Time', 'وقت النهاية'],
                    'card_number': ['Card Number', 'رقم البطاقة'],
                    'privilege': ['Privilege', 'الصلاحية'], # 0=User
                    'password': ['Password', 'كلمة مرور الجهاز', 'كلمة المرور'],
                    'group_id': ['Group ID', 'رقم المجموعة'],
                    # Weekend Settings
                    'weekend_type': ['Weekend Type', 'نوع العطلة', 'نوع الإجازة الأسبوعية'], 
                    'weekend_days': ['Weekend Days', 'أيام العطلة'],
                    # Initial Salary & Balance
                    'previous_balance': ['Previous Balance', 'رصيد سابق'],
                    'init_salary_month': ['Initial Salary Month', 'راتب أولي - الشهر', 'الشهر'],
                    'init_salary_year': ['Initial Salary Year', 'راتب أولي - السنة', 'السنة'],
                    'allowances': ['Allowances', 'البدلات'],
                    'deductions': ['Deductions', 'الخصومات'],
                }
                
                # البحث عن أفضل مطابقة لكل عمود مطلوب
                for key, possibilities in possible_cols.items():
                    for col in possibilities:
                        if col in df.columns:
                            column_mapping[key] = col
                            break
                
                print(f"Mapped Columns Result: {column_mapping}")

                # التحقق من وجود الأعمدة الأساسية
                required_keys = ['name', 'employee_number', 'department', 'position', 'hire_date', 'salary']
                missing_keys = [k for k in required_keys if k not in column_mapping]
                
                if missing_keys:
                    friendly_names = {'name': 'Name', 'employee_number': 'Employee Number', 'department': 'Department', 'position': 'Position', 'hire_date': 'Hire Date', 'salary': 'Salary'}
                    found_cols = ", ".join(df.columns.tolist())
                    error_msg = f'الملف يفتقد الأعمدة الأساسية التالية: {", ".join([friendly_names[k] for k in missing_keys])}. الأعمدة المكتشفة: {found_cols}'
                    print(f"Import aborted: {error_msg}")
                    flash(error_msg, 'error')
                    return redirect(request.url)
                
                conn = get_db_connection()
                success_count = 0
                error_count = 0
                total_rows = len(df)
                print(f"Starting to process {total_rows} rows...")
                
                for index, row in df.iterrows():
                    try:
                        # تحويل التاريخ للتنسيق الصحيح (Fix NaTType error)
                        h_date_val = row[column_mapping['hire_date']]
                        try:
                            if pd.isnull(h_date_val):
                                # Default to today if missing (or handle as error if strict)
                                from datetime import date
                                hire_date = date.today().strftime('%Y-%m-%d')
                            else:
                                hire_date = pd.to_datetime(h_date_val).strftime('%Y-%m-%d')
                        except:
                            from datetime import date
                            hire_date = date.today().strftime('%Y-%m-%d')
                        
                        # معالجة الشفت
                        shift_name = None
                        if 'shift_name' in column_mapping:
                            shift_name = str(row[column_mapping['shift_name']]).strip()
                        if shift_name and shift_name.lower() not in ('nan', 'none', ''):
                            # التحقق مما إذا كان الشفت موجوداً
                            existing_shift = conn.execute('SELECT name FROM shift_types WHERE name = ?', (shift_name,)).fetchone()
                            
                            if not existing_shift:
                                # إنشاء شفت جديد
                                start_col = column_mapping.get('shift_start')
                                end_col = column_mapping.get('shift_end')
                                
                                start_time = str(row.get(start_col, '09:00')).strip() if start_col else '09:00'
                                end_time = str(row.get(end_col, '17:00')).strip() if end_col else '17:00'
                                
                                if start_time.lower() in ('nan', 'none', ''): start_time = '09:00'
                                if end_time.lower() in ('nan', 'none', ''): end_time = '17:00'

                                # تنظيف تنسيق الوقت (مثال: 9:00 -> 09:00)
                                try:
                                    if ':' in start_time:
                                        parts = start_time.split(':')
                                        start_time = f"{int(float(parts[0])):02d}:{int(float(parts[1])):02d}"
                                except:
                                    start_time = '09:00'
                                    
                                try:
                                    if ':' in end_time:
                                        parts = end_time.split(':')
                                        end_time = f"{int(float(parts[0])):02d}:{int(float(parts[1])):02d}"
                                except:
                                    end_time = '17:00'

                                conn.execute('''
                                    INSERT INTO shift_types (name, start_time, end_time, is_active)
                                    VALUES (?, ?, ?, 1)
                                ''', (shift_name, start_time, end_time))
                                print(f"Created new shift: {shift_name} ({start_time}-{end_time})")

                        # معالجة القسم (تأكد من وجوده في جدول الأقسام الرئيسي ليظهر في القوائم)
                        dept_name = str(row[column_mapping['department']]).strip()
                        if dept_name and dept_name.lower() not in ('nan', 'none', ''):
                            try:
                                existing_dept = conn.execute('SELECT name FROM departments_master WHERE name = ?', (dept_name,)).fetchone()
                                if not existing_dept:
                                    conn.execute('INSERT INTO departments_master (name, is_active) VALUES (?, 1)', (dept_name,))
                            except: pass

                        # معالجة المنصب (تأكد من وجوده في جدول المناصب الرئيسي ليظهر في القوائم)
                        pos_name = str(row[column_mapping['position']]).strip()
                        if pos_name and pos_name.lower() not in ('nan', 'none', ''):
                            try:
                                existing_pos = conn.execute('SELECT name FROM positions_master WHERE name = ?', (pos_name,)).fetchone()
                                if not existing_pos:
                                    conn.execute('INSERT INTO positions_master (name, is_active) VALUES (?, 1)', (pos_name,))
                            except: pass

                        # إدراج بيانات الموظف في قاعدة البيانات باستخدام المسميات المرنة
                        # --- Extract Extra Fields ---
                        def get_row_val(key, default=''):
                            col = column_mapping.get(key)
                            if not col: return default
                            val = row.get(col)
                            if pd.isnull(val): return default
                            return str(val).strip()

                        cost_center = get_row_val('cost_center')
                        arabic_name = get_row_val('arabic_name')
                        card_number = get_row_val('card_number')
                        password = get_row_val('password')
                        group_id = get_row_val('group_id')
                        phone = get_row_val('phone')
                        email = get_row_val('email')
                        address = get_row_val('address')
                        
                        try:
                            priv_col = column_mapping.get('privilege')
                            priv_val = row.get(priv_col, 0) if priv_col else 0
                            privilege = int(float(priv_val)) if pd.notnull(priv_val) and str(priv_val).strip() != '' else 0
                        except:
                            privilege = 0

                        # Weekend Logic
                        weekly_leave_days = 2
                        weekly_leave_start = 5
                        weekly_leave_selected_days = "5,6"
                        
                        w_type = get_row_val('weekend_type')
                        if w_type:
                            if 'جمعة' in w_type and 'سبت' in w_type:
                                weekly_leave_selected_days = "5,6"
                                weekly_leave_days = 2
                            elif 'جمعة' in w_type:
                                weekly_leave_selected_days = "5"
                                weekly_leave_days = 1
                        
                        # Initial Balance
                        try:
                            pb_col = column_mapping.get('previous_balance')
                            pb_val = row.get(pb_col, 0) if pb_col else 0
                            previous_leave_balance = float(pb_val) if pd.notnull(pb_val) and str(pb_val).strip() != '' else 0.0
                        except:
                            previous_leave_balance = 0.0

                        # إدراج بيانات الموظف في قاعدة البيانات باستخدام المسميات المرنة
                        cursor = conn.cursor()
                        cursor.execute('''
                            INSERT INTO employees (name, employee_number, department, position, hire_date, salary,
                                                   phone, email, address, shift_type, cost_center, arabic_name,
                                                   card_number, privilege, password, group_id,
                                                   weekly_leave_days, weekly_leave_start, weekly_leave_selected_days,
                                                   previous_leave_balance)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ''', (
                            str(row[column_mapping['name']]),
                            str(row[column_mapping['employee_number']]),
                            str(row[column_mapping['department']]),
                            str(row[column_mapping['position']]),
                            hire_date,
                            float(row[column_mapping['salary']]),
                            phone,
                            email,
                            address,
                            shift_name if shift_name and shift_name.lower() not in ('nan', 'none', '') else None,
                            cost_center,
                            arabic_name,
                            card_number,
                            privilege,
                            password,
                            group_id,
                            weekly_leave_days,
                            weekly_leave_start,
                            weekly_leave_selected_days,
                            previous_leave_balance
                        ))
                        
                        emp_id = cursor.lastrowid
                        
                        # Handle Initial Salary
                        try:
                            s_month_col = column_mapping.get('init_salary_month')
                            s_year_col = column_mapping.get('init_salary_year')
                            
                            s_month_raw = row.get(s_month_col) if s_month_col else None
                            s_year_raw = row.get(s_year_col) if s_year_col else None
                            
                            # Convert to int safely
                            s_month = int(float(s_month_raw)) if pd.notnull(s_month_raw) and str(s_month_raw).strip() != '' else None
                            s_year = int(float(s_year_raw)) if pd.notnull(s_year_raw) and str(s_year_raw).strip() != '' else None
                            
                            if s_month and s_year:
                                base_sal = float(row[column_mapping['salary']])
                                adds_col = column_mapping.get('allowances')
                                adds_raw = row.get(adds_col, 0) if adds_col else 0
                                adds = float(adds_raw) if pd.notnull(adds_raw) and str(adds_raw).strip() != '' else 0.0
                                
                                deds_col = column_mapping.get('deductions')
                                deds_raw = row.get(deds_col, 0) if deds_col else 0
                                deds = float(deds_raw) if pd.notnull(deds_raw) and str(deds_raw).strip() != '' else 0.0
                                
                                net = base_sal + adds - deds
                                conn.execute('''
                                    INSERT INTO salaries (employee_id, month, year, base_salary, allowances, deductions, net_salary, payment_date)
                                    VALUES (?, ?, ?, ?, ?, ?, ?, DATE('now'))
                                ''', (emp_id, s_month, s_year, base_sal, adds, deds, net))
                        except Exception as e:
                            print(f"Skipped initial salary for row {index}: {e}")
                        success_count += 1
                        
                        # Trigger ADMS Sync
                        try:
                            queue_adms_user_update(emp_id)
                        except Exception as e:
                            print(f"Failed to queue ADMS sync for employee {emp_id}: {e}")

                    except Exception as e:
                        error_count += 1
                        print(f"Error importing row {index}: {e}")
                
                # CRITICAL: Commit changes to database
                conn.commit()
                
                summary = {
                    'total_rows': total_rows,
                    'inserted': success_count,
                    'updated': 0, # Logic currently inserts only
                    'skipped': error_count,
                    'preview_rows': total_rows if total_rows < 5 else 5,
                    'duplicates_in_file': 0,
                    'detected_headers': list(column_mapping.keys()),
                    'used_mapping': column_mapping,
                    'errors': [] # Capture meaningful errors if possible
                }
                
                print(f"Import Summary: Successfully imported {success_count}, failed {error_count}")
                
                if success_count > 0:
                    flash(f'تم استيراد {success_count} موظف بنجاح', 'success')
                if error_count > 0:
                    flash(f'فشل استيراد {error_count} موظف. راجع السجلات للتفاصيل', 'warning')
                    
                # return redirect(url_for('employee.employees')) # Old behavior
                return render_template('import_employees.html', summary=summary)
                
            except Exception as e:
                import traceback
                error_traceback = traceback.format_exc()
                print(f"CRITICAL ERROR during file processing:\n{error_traceback}")
                flash(f'حدث خطأ في معالجة الملف: {str(e)}', 'error')
                return redirect(request.url)
            finally:
                if 'conn' in locals():
                    pass # conn.close() removed to prevent leak in Flask g
    
    return render_template('import_employees.html')

@employee_bp.route('/employees/import/template')
@login_required
def download_template():
    # إنشاء ملف Excel فارغ مع الأعمدة المطلوبة
    columns = [
        'Employee Number (Fingerprint ID)', 'Name', 'Arabic Name', 'Department', 'Position', 
        'Hire Date', 'Salary', 'Cost Center', 'Phone', 'Email', 'Address', 
        'Shift Name', 'Shift Start Time', 'Shift End Time',
        'Card Number', 'Privilege', 'Password', 'Group ID',
        'Weekend Type', 'Previous Balance',
        'Initial Salary Month', 'Initial Salary Year', 'Allowances', 'Deductions'
    ]
    df = pd.DataFrame(columns=columns)
    
    # إضافة مثال
    example_row = {
        'Employee Number (Fingerprint ID)': '1001',
        'Name': 'مثال: محمد أحمد',
        'Arabic Name': 'محمد أحمد',
        'Department': 'IT',
        'Position': 'Developer', 
        'Hire Date': '2023-01-01',
        'Salary': 5000,
        'Cost Center': 'CC-001',
        'Phone': '05xxxxxxxx',
        'Email': 'email@example.com',
        'Address': 'Riyadh',
        'Shift Name': 'صباحي',
        'Shift Start Time': '09:00',
        'Shift End Time': '17:00',
        'Card Number': '123456',
        'Privilege': 0,
        'Password': '123',
        'Group ID': '1',
        'Weekend Type': 'جمعة وسبت',
        'Previous Balance': 0,
        'Initial Salary Month': '',
        'Initial Salary Year': '',
        'Allowances': 0,
        'Deductions': 0
    }
    df.loc[0] = example_row
    
    # حفظ الملف في الذاكرة
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False)
    output.seek(0)
    
    return send_file(
        output,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name='employees_template.xlsx'
    )

@employee_bp.route('/api/search-employees')
@login_required
def api_search_employees():
    """API للبحث عن الموظفين بالاسم أو رقم الموظف"""
    try:
        query = request.args.get('q', '').strip()
        
        if len(query) < 2:
            return jsonify({
                'success': True,
                'employees': []
            })
        
        conn = get_db_connection()
        
        # البحث بالاسم أو رقم الموظف
        employees = conn.execute('''
            SELECT id, name, employee_number, department, position
            FROM employees 
            WHERE name LIKE ? OR employee_number LIKE ? OR name LIKE ? OR employee_number LIKE ?
            ORDER BY name ASC
            LIMIT 10
        ''', (f'%{query}%', f'%{query}%', f'{query}%', f'{query}%')).fetchall()
        
        pass # conn.close() removed to prevent leak in Flask g
        
        # تحويل النتائج إلى قائمة
        employees_list = []
        for emp in employees:
            employees_list.append({
                'id': emp['id'],
                'name': emp['name'],
                'employee_number': emp['employee_number'],
                'department': emp['department'],
                'position': emp['position']
            })
        
        return jsonify({
            'success': True,
            'employees': employees_list
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'message': str(e)
        })

@employee_bp.route('/api/employees')
@login_required
def api_employees():
    """API لجلب قائمة الموظفين للبحث"""
    try:
        conn = get_db_connection()
        
        # التحقق من وجود عمود active
        try:
            employees = conn.execute('''
                SELECT id, name, employee_number, department 
                FROM employees 
                WHERE active = 1 
                ORDER BY name
            ''').fetchall()
        except:
            # إذا لم يكن عمود active موجود، جلب جميع الموظفين
            employees = conn.execute('''
                SELECT id, name, employee_number, department 
                FROM employees 
                ORDER BY name
            ''').fetchall()
        
        pass # conn.close() removed to prevent leak in Flask g
        
        return jsonify({
            'success': True,
            'employees': [dict(employee) for employee in employees]
        })
        
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@employee_bp.route('/api/departments')
@login_required
def api_departments():
    """API لجلب الأقسام من جدول departments_master"""
    try:
        conn = get_db_connection()
        try:
            rows = conn.execute('''
                SELECT name FROM departments_master WHERE is_active = 1 ORDER BY name
            ''').fetchall()
            departments = [row['name'] if isinstance(row, sqlite3.Row) else row[0] for row in rows]
        except:
            # Fallback if table issues
            rows = conn.execute('''
                SELECT DISTINCT department 
                FROM employees 
                WHERE department IS NOT NULL AND TRIM(department) <> ''
                ORDER BY department
            ''').fetchall()
            departments = [row['department'] if isinstance(row, sqlite3.Row) else row[0] for row in rows]
            
        pass # conn.close() removed to prevent leak in Flask g
        return jsonify({'success': True, 'departments': departments})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@employee_bp.route('/api/positions')
@login_required
def api_positions():
    """API لجلب الوظائف من جدول positions_master"""
    try:
        conn = get_db_connection()
        try:
            rows = conn.execute('''
                SELECT name FROM positions_master WHERE is_active = 1 ORDER BY name
            ''').fetchall()
            positions = [row['name'] if isinstance(row, sqlite3.Row) else row[0] for row in rows]
        except:
             positions = []

        pass # conn.close() removed to prevent leak in Flask g
        return jsonify({'success': True, 'positions': positions})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@employee_bp.route('/api/departments/add', methods=['POST'])
@login_required
def add_department_api():
    try:
        data = request.get_json()
        name = data.get('name')
        if not name:
            return jsonify({'success': False, 'message': 'اسم القسم مطلوب'})
            
        conn = get_db_connection()
        try:
            # Check if exists
            exists = conn.execute('SELECT 1 FROM departments_master WHERE name = ?', (name,)).fetchone()
            if exists:
                 return jsonify({'success': False, 'message': 'هذا القسم موجود بالفعل'})

            conn.execute('INSERT INTO departments_master (name, is_active, created_at) VALUES (?, 1, CURRENT_TIMESTAMP)', (name,))
            conn.commit()
            return jsonify({'success': True, 'message': 'تم إضافة القسم بنجاح'})
        except Exception as e:
             return jsonify({'success': False, 'message': str(e)})
        finally:
            pass # conn.close() removed to prevent leak in Flask g
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@employee_bp.route('/api/positions/add', methods=['POST'])
@login_required
def add_position_api():
    try:
        data = request.get_json()
        name = data.get('name')
        if not name:
            return jsonify({'success': False, 'message': 'اسم المنصب مطلوب'})
            
        conn = get_db_connection()
        try:
            # Check if exists
            exists = conn.execute('SELECT 1 FROM positions_master WHERE name = ?', (name,)).fetchone()
            if exists:
                 return jsonify({'success': False, 'message': 'هذا المنصب موجود بالفعل'})

            conn.execute('INSERT INTO positions_master (name, is_active, created_at) VALUES (?, 1, CURRENT_TIMESTAMP)', (name,))
            conn.commit()
            return jsonify({'success': True, 'message': 'تم إضافة المنصب بنجاح'})
        except Exception as e:
             return jsonify({'success': False, 'message': str(e)})
        finally:
            pass # conn.close() removed to prevent leak in Flask g
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@employee_bp.route('/api/departments/all', methods=['DELETE'])
@login_required
@require_permission('admin.settings')
def delete_all_departments_api():
    try:
        conn = get_db_connection()
        try:
            conn.execute('DELETE FROM departments_master')
            conn.commit()
            return jsonify({'success': True, 'message': 'تم حذف جميع الأقسام بنجاح'})
        except Exception as e:
            return jsonify({'success': False, 'message': str(e)})
        finally:
            pass # conn.close() removed to prevent leak in Flask g
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@employee_bp.route('/api/positions/all', methods=['DELETE'])
@login_required
@require_permission('admin.settings')
def delete_all_positions_api():
    try:
        conn = get_db_connection()
        try:
            conn.execute('DELETE FROM positions_master')
            conn.commit()
            return jsonify({'success': True, 'message': 'تم حذف جميع المناصب بنجاح'})
        except Exception as e:
            return jsonify({'success': False, 'message': str(e)})
        finally:
            pass # conn.close() removed to prevent leak in Flask g
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})

@employee_bp.route('/structure')
@login_required
def manage_structure():
    return render_template('manage_structure.html')

@employee_bp.route('/org-chart')
@login_required
def org_chart():
    return render_template('org_chart.html')

@employee_bp.route('/api/org-chart-data')
@login_required
def org_chart_data():
    conn = get_db_connection()
    employees = conn.execute('SELECT id, name, manager_id, position, department FROM employees WHERE is_active=1').fetchall()
    pass # conn.close() removed to prevent leak in Flask g
    data = []
    for emp in employees:
        data.append({
            'id': str(emp['id']),
            'name': emp['name'],
            'manager_id': str(emp['manager_id']) if emp['manager_id'] else '',
            'position': emp['position'] or '',
            'department': emp['department'] or ''
        })
    return jsonify(data)

# ==========================================
# DEPENDENTS APIs (For Desktop UI)
# ==========================================
@employee_bp.route('/api/employees/dependents', methods=['GET'])
@login_required
def get_dependents():
    employee_id = request.args.get('employee_id')
    if not employee_id:
        return jsonify({"success": False, "message": "Employee ID required"})
    
    conn = get_db_connection()
    deps = conn.execute('SELECT * FROM dependents WHERE employee_id = ?', (employee_id,)).fetchall()
    pass # conn.close() removed to prevent leak in Flask g
    
    return jsonify({"success": True, "data": [dict(d) for d in deps]})

@employee_bp.route('/api/employees/dependents', methods=['POST'])
@login_required
def add_dependent():
    try:
        data = request.json
        employee_id = data.get('employee_id')
        name = data.get('name')
        relation = data.get('relation')
        
        if not employee_id or not name or not relation:
            return jsonify({"success": False, "message": "Missing required fields"})
            
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO dependents (employee_id, name, relation, dob, gender)
            VALUES (?, ?, ?, ?, ?)
        ''', (employee_id, name, relation, data.get('dob'), data.get('gender')))
        conn.commit()
        
        dep_id = cursor.lastrowid
        new_dep = conn.execute('SELECT * FROM dependents WHERE id = ?', (dep_id,)).fetchone()
        pass # conn.close() removed to prevent leak in Flask g
        
        return jsonify({"success": True, "data": dict(new_dep)})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)})

@employee_bp.route('/api/employees/dependents/<int:id>', methods=['DELETE'])
@login_required
def delete_dependent(id):
    try:
        conn = get_db_connection()
        conn.execute('DELETE FROM dependents WHERE id = ?', (id,))
        conn.commit()
        pass # conn.close() removed to prevent leak in Flask g
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)})

# ==========================================
# ASSETS APIs (For Desktop UI)
# ==========================================
@employee_bp.route('/api/employees/assets', methods=['GET'])
@login_required
def get_assets():
    employee_id = request.args.get('employee_id')
    if not employee_id:
        return jsonify({"success": False, "message": "Employee ID required"})
    
    conn = get_db_connection()
    assets = conn.execute('SELECT * FROM assets WHERE employee_id = ?', (employee_id,)).fetchall()
    pass # conn.close() removed to prevent leak in Flask g
    
    return jsonify({"success": True, "data": [dict(a) for a in assets]})

@employee_bp.route('/api/employees/assets', methods=['POST'])
@login_required
def add_asset():
    try:
        data = request.json
        employee_id = data.get('employee_id')
        asset_name = data.get('asset_name')
        
        if not employee_id or not asset_name:
            return jsonify({"success": False, "message": "Missing required fields"})
            
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO assets (employee_id, asset_name, asset_code, issue_date, return_date, status)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (employee_id, asset_name, data.get('asset_code'), data.get('issue_date'), data.get('return_date'), data.get('status', 'active')))
        conn.commit()
        
        asset_id = cursor.lastrowid
        new_asset = conn.execute('SELECT * FROM assets WHERE id = ?', (asset_id,)).fetchone()
        pass # conn.close() removed to prevent leak in Flask g
        
        return jsonify({"success": True, "data": dict(new_asset)})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)})

@employee_bp.route('/api/employees/assets/<int:id>', methods=['DELETE'])
@login_required
def delete_asset():
    # ID passed in route
    pass # Wait, let's fix route