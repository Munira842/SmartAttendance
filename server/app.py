import os
from datetime import datetime, date, timedelta, timezone
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from jose import jwt, JWTError
from passlib.context import CryptContext
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, String, Integer, DateTime, Date, ForeignKey, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker, Session

load_dotenv()
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./attendance.db")
JWT_SECRET = os.getenv("JWT_SECRET", "DEV_ONLY_CHANGE_THIS_SECRET")
ALGORITHM = "HS256"
TOKEN_MINUTES = 8 * 60

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

class Base(DeclarativeBase):
    pass

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="employee")
    employee_id: Mapped[Optional[int]] = mapped_column(ForeignKey("employees.id"), nullable=True)

class Employee(Base):
    __tablename__ = "employees"
    id: Mapped[int] = mapped_column(primary_key=True)
    employee_no: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(160))
    department: Mapped[str] = mapped_column(String(100), default="")
    device_user_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)

class Attendance(Base):
    __tablename__ = "attendance"
    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), index=True)
    event_type: Mapped[str] = mapped_column(String(10))  # IN / OUT
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    source: Mapped[str] = mapped_column(String(30), default="manual_demo")
    device_event_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, unique=True)

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token")
app = FastAPI(title="Smart Attendance API", version="0.1.0")

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def create_token(user: User):
    exp = datetime.now(timezone.utc) + timedelta(minutes=TOKEN_MINUTES)
    return jwt.encode({"sub": str(user.id), "role": user.role, "exp": exp}, JWT_SECRET, algorithm=ALGORITHM)

def current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    error = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="جلسة الدخول غير صالحة")
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[ALGORITHM])
        uid = int(payload.get("sub", "0"))
    except (JWTError, ValueError):
        raise error
    user = db.get(User, uid)
    if not user:
        raise error
    return user

def admin_user(user: User = Depends(current_user)):
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="هذه العملية متاحة للإدارة فقط")
    return user

class EmployeeIn(BaseModel):
    employee_no: str = Field(min_length=1, max_length=40)
    full_name: str = Field(min_length=2, max_length=160)
    department: str = ""
    device_user_id: Optional[str] = None

class AttendanceIn(BaseModel):
    employee_id: int
    event_type: str
    occurred_at: Optional[datetime] = None

@app.on_event("startup")
def startup():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        username = os.getenv("ADMIN_USERNAME", "admin")
        password = os.getenv("ADMIN_PASSWORD", "ChangeThis-Immediately-123!")
        if not db.query(User).filter_by(username=username).first():
            db.add(User(username=username, password_hash=pwd_context.hash(password), role="admin"))
            db.commit()
    finally:
        db.close()

@app.get("/health")
def health():
    return {"status": "ok", "service": "Smart Attendance API"}

@app.post("/auth/token")
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter_by(username=form.username).first()
    if not user or not pwd_context.verify(form.password, user.password_hash):
        raise HTTPException(status_code=401, detail="اسم المستخدم أو كلمة المرور غير صحيحة")
    return {"access_token": create_token(user), "token_type": "bearer", "role": user.role, "username": user.username}

@app.get("/me")
def me(user: User = Depends(current_user)):
    return {"id": user.id, "username": user.username, "role": user.role, "employee_id": user.employee_id}

@app.get("/employees")
def employees(db: Session = Depends(get_db), user: User = Depends(current_user)):
    query = db.query(Employee).order_by(Employee.id.desc())
    if user.role != "admin":
        if not user.employee_id:
            return []
        query = query.filter(Employee.id == user.employee_id)
    return [{"id": e.id, "employee_no": e.employee_no, "full_name": e.full_name,
             "department": e.department, "device_user_id": e.device_user_id} for e in query.all()]

@app.post("/employees")
def add_employee(data: EmployeeIn, db: Session = Depends(get_db), _: User = Depends(admin_user)):
    if db.query(Employee).filter_by(employee_no=data.employee_no).first():
        raise HTTPException(status_code=409, detail="رقم الموظف مستخدم مسبقًا")
    e = Employee(**data.model_dump())
    db.add(e)
    db.commit()
    db.refresh(e)
    return {"id": e.id, "message": "تمت إضافة الموظف"}

@app.get("/attendance")
def attendance(limit: int = 200, db: Session = Depends(get_db), user: User = Depends(current_user)):
    q = db.query(Attendance, Employee).join(Employee, Attendance.employee_id == Employee.id)
    if user.role != "admin":
        if not user.employee_id:
            return []
        q = q.filter(Employee.id == user.employee_id)
    rows = q.order_by(Attendance.occurred_at.desc()).limit(min(limit, 500)).all()
    return [{"id": a.id, "employee_id": e.id, "employee_name": e.full_name,
             "employee_no": e.employee_no, "event_type": a.event_type,
             "occurred_at": a.occurred_at.isoformat(), "source": a.source} for a, e in rows]

@app.post("/attendance")
def add_attendance(data: AttendanceIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role != "admin" and user.employee_id != data.employee_id:
        raise HTTPException(status_code=403, detail="لا يمكنك تسجيل حركة لموظف آخر")
    if data.event_type not in ("IN", "OUT"):
        raise HTTPException(status_code=400, detail="نوع الحركة يجب أن يكون IN أو OUT")
    if not db.get(Employee, data.employee_id):
        raise HTTPException(status_code=404, detail="الموظف غير موجود")
    event_time = data.occurred_at or datetime.now(timezone.utc)
    a = Attendance(employee_id=data.employee_id, event_type=data.event_type,
                   occurred_at=event_time, source="manual_demo")
    db.add(a)
    db.commit()
    return {"message": "تم تسجيل الحركة التجريبية", "id": a.id}

@app.get("/dashboard")
def dashboard(db: Session = Depends(get_db), user: User = Depends(current_user)):
    today = date.today()
    if user.role == "admin":
        total = db.query(func.count(Employee.id)).scalar() or 0
        rows = db.query(Attendance, Employee).join(Employee).filter(func.date(Attendance.occurred_at) == today).all()
    else:
        total = 1 if user.employee_id else 0
        rows = db.query(Attendance, Employee).join(Employee).filter(
            func.date(Attendance.occurred_at) == today, Employee.id == user.employee_id
        ).all()
    latest = {}
    for a, e in rows:
        if e.id not in latest or a.occurred_at > latest[e.id].occurred_at:
            latest[e.id] = a
    present = sum(1 for a in latest.values() if a.event_type == "IN")
    return {"date": today.isoformat(), "total_employees": total,
            "present": present, "not_checked_in": max(total - present, 0),
            "today_events": len(rows)}
