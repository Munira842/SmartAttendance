import sys
import requests
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QMessageBox, QTableWidget, QTableWidgetItem,
    QStackedWidget, QFormLayout, QComboBox, QHeaderView
)

APP_TITLE = "Smart Attendance"

class Api:
    def __init__(self):
        self.base = ""
        self.token = ""

    def request(self, method, path, **kwargs):
        headers = kwargs.pop("headers", {})
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        response = requests.request(method, self.base.rstrip("/") + path,
                                    headers=headers, timeout=20, **kwargs)
        if response.status_code >= 400:
            try:
                message = response.json().get("detail", response.text)
            except Exception:
                message = response.text
            raise RuntimeError(str(message))
        return response.json() if response.content else {}

class Login(QWidget):
    def __init__(self, api, on_success):
        super().__init__()
        self.api, self.on_success = api, on_success
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignCenter)
        title = QLabel("Smart Attendance")
        title.setStyleSheet("font-size:28px;font-weight:700;color:#24465c")
        subtitle = QLabel("نظام إدارة الحضور والانصراف")
        self.server = QLineEdit("http://127.0.0.1:8000")
        self.server.setPlaceholderText("عنوان الخادم")
        self.username = QLineEdit()
        self.username.setPlaceholderText("اسم المستخدم")
        self.password = QLineEdit()
        self.password.setPlaceholderText("كلمة المرور")
        self.password.setEchoMode(QLineEdit.Password)
        btn = QPushButton("تسجيل الدخول")
        btn.clicked.connect(self.login)
        for w in (title, subtitle, self.server, self.username, self.password, btn):
            w.setMaximumWidth(360)
            layout.addWidget(w, alignment=Qt.AlignHCenter)
        self.setLayoutDirection(Qt.RightToLeft)

    def login(self):
        try:
            self.api.base = self.server.text().strip()
            r = requests.post(self.api.base.rstrip("/") + "/auth/token",
                              data={"username": self.username.text(), "password": self.password.text()},
                              timeout=20)
            if r.status_code != 200:
                raise RuntimeError(r.json().get("detail", "تعذر تسجيل الدخول"))
            data = r.json()
            self.api.token = data["access_token"]
            self.on_success(data)
        except Exception as e:
            QMessageBox.critical(self, "خطأ", str(e))

class Dashboard(QWidget):
    def __init__(self, api, role):
        super().__init__()
        self.api, self.role = api, role
        self.layout = QVBoxLayout(self)
        self.setLayoutDirection(Qt.RightToLeft)
        heading = QLabel("لوحة التحكم")
        heading.setStyleSheet("font-size:24px;font-weight:700")
        self.layout.addWidget(heading)
        self.summary = QLabel("جارٍ تحميل الملخص...")
        self.summary.setStyleSheet("font-size:16px;padding:16px;background:#eaf1f5;border-radius:8px")
        self.layout.addWidget(self.summary)
        self.refresh_btn = QPushButton("تحديث")
        self.refresh_btn.clicked.connect(self.refresh)
        self.layout.addWidget(self.refresh_btn)
        self.refresh()

    def refresh(self):
        try:
            d = self.api.request("GET", "/dashboard")
            self.summary.setText(
                f"التاريخ: {d['date']}     الموظفون: {d['total_employees']}     "
                f"حضور اليوم: {d['present']}     لم يسجلوا دخولًا: {d['not_checked_in']}     "
                f"الحركات: {d['today_events']}"
            )
        except Exception as e:
            self.summary.setText(str(e))

class Employees(QWidget):
    def __init__(self, api, is_admin):
        super().__init__()
        self.api, self.is_admin = api, is_admin
        self.setLayoutDirection(Qt.RightToLeft)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("الموظفون"))
        if is_admin:
            form = QFormLayout()
            self.no = QLineEdit()
            self.name = QLineEdit()
            self.dept = QLineEdit()
            self.device = QLineEdit()
            form.addRow("رقم الموظف", self.no)
            form.addRow("الاسم", self.name)
            form.addRow("القسم", self.dept)
            form.addRow("رقم المستخدم في جهاز البصمة", self.device)
            add = QPushButton("إضافة موظف")
            add.clicked.connect(self.add_employee)
            layout.addLayout(form)
            layout.addWidget(add)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["رقم الموظف", "الاسم", "القسم", "رقم البصمة"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(self.table)
        refresh = QPushButton("تحديث القائمة")
        refresh.clicked.connect(self.refresh)
        layout.addWidget(refresh)
        self.refresh()

    def refresh(self):
        try:
            rows = self.api.request("GET", "/employees")
            self.table.setRowCount(len(rows))
            for i, e in enumerate(rows):
                for j, key in enumerate(("employee_no", "full_name", "department", "device_user_id")):
                    self.table.setItem(i, j, QTableWidgetItem(str(e.get(key) or "")))
        except Exception as e:
            QMessageBox.warning(self, "تعذر تحميل الموظفين", str(e))

    def add_employee(self):
        try:
            self.api.request("POST", "/employees", json={
                "employee_no": self.no.text().strip(),
                "full_name": self.name.text().strip(),
                "department": self.dept.text().strip(),
                "device_user_id": self.device.text().strip() or None
            })
            self.no.clear(); self.name.clear(); self.dept.clear(); self.device.clear()
            self.refresh()
            QMessageBox.information(self, "تم", "تمت إضافة الموظف")
        except Exception as e:
            QMessageBox.critical(self, "خطأ", str(e))

class Attendance(QWidget):
    def __init__(self, api, is_admin):
        super().__init__()
        self.api, self.is_admin = api, is_admin
        self.setLayoutDirection(Qt.RightToLeft)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("سجل الحضور والانصراف"))
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["رقم الموظف", "الموظف", "الحركة", "الوقت", "المصدر"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(self.table)
        refresh = QPushButton("تحديث السجل")
        refresh.clicked.connect(self.refresh)
        layout.addWidget(refresh)
        self.refresh()

    def refresh(self):
        try:
            rows = self.api.request("GET", "/attendance")
            self.table.setRowCount(len(rows))
            for i, a in enumerate(rows):
                values = [a["employee_no"], a["employee_name"],
                          "حضور" if a["event_type"] == "IN" else "انصراف",
                          a["occurred_at"], a["source"]]
                for j, value in enumerate(values):
                    self.table.setItem(i, j, QTableWidgetItem(str(value)))
        except Exception as e:
            QMessageBox.warning(self, "خطأ", str(e))

class MainWindow(QMainWindow):
    def __init__(self, api, user):
        super().__init__()
        self.api, self.user = api, user
        self.setWindowTitle(APP_TITLE)
        self.resize(1100, 720)
        self.setLayoutDirection(Qt.RightToLeft)
        root = QWidget()
        outer = QHBoxLayout(root)
        nav = QVBoxLayout()
        self.stack = QStackedWidget()
        is_admin = user.get("role") == "admin"
        pages = [
            ("لوحة التحكم", Dashboard(api, user.get("role"))),
            ("الموظفون", Employees(api, is_admin)),
            ("سجل الحضور", Attendance(api, is_admin)),
        ]
        for title, page in pages:
            btn = QPushButton(title)
            btn.clicked.connect(lambda checked=False, p=page: self.stack.setCurrentWidget(p))
            nav.addWidget(btn)
            self.stack.addWidget(page)
        nav.addStretch()
        who = QLabel(f"{user.get('username')} — {user.get('role')}")
        nav.addWidget(who)
        outer.addLayout(nav, 1)
        outer.addWidget(self.stack, 5)
        self.setCentralWidget(root)
        self.setStyleSheet("""
            QWidget { font-family: 'Segoe UI'; font-size: 14px; }
            QPushButton { padding: 10px; background: #24465c; color: white; border: 0; border-radius: 5px; }
            QPushButton:hover { background: #356782; }
            QLineEdit { padding: 9px; border: 1px solid #bdcbd3; border-radius: 5px; }
            QTableWidget { gridline-color: #d8e0e5; }
        """)

class App(QMainWindow):
    def __init__(self):
        super().__init__()
        self.api = Api()
        self.setWindowTitle(APP_TITLE)
        self.resize(900, 600)
        self.login_page = Login(self.api, self.logged_in)
        self.setCentralWidget(self.login_page)

    def logged_in(self, data):
        user = {"username": data.get("username"), "role": data.get("role")}
        self.main = MainWindow(self.api, user)
        self.main.show()
        self.close()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setLayoutDirection(Qt.RightToLeft)
    window = App()
    window.show()
    sys.exit(app.exec())
