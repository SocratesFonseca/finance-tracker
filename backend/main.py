from fastapi import FastAPI, HTTPException, Depends, status, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel, Field
from typing import List, Literal, Optional
from datetime import date, datetime, timedelta
import psycopg2
from psycopg2.extras import RealDictCursor
import hashlib
import logging
import os
from groq import Groq
from passlib.context import CryptContext
from jose import JWTError, jwt
from fastapi_mail import FastMail, MessageSchema, ConnectionConfig
import secrets
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

logger = logging.getLogger("finance_tracker")

app = FastAPI(title="Finance Tracker API")

# Rate limiting
def client_address(request: Request) -> str:
    # Vercel sets this header itself, so visitors cannot spoof it there.
    if os.getenv("VERCEL"):
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return get_remote_address(request)

limiter = Limiter(key_func=client_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# CORS middleware
frontend_url = os.getenv("FRONTEND_URL", "http://localhost:5173")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:5173", frontend_url],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# JWT Configuration
SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY and os.getenv("DATABASE_URL"):
    # The hosted connection string already holds a strong random password, so a
    # signing key can be derived from it. Set SECRET_KEY to override.
    SECRET_KEY = hashlib.sha256(
        ("finance-tracker-jwt:" + os.environ["DATABASE_URL"]).encode()
    ).hexdigest()
if not SECRET_KEY:
    if os.getenv("VERCEL") or os.getenv("RAILWAY_ENVIRONMENT"):
        raise RuntimeError("Set DATABASE_URL or SECRET_KEY in the hosting environment variables")
    SECRET_KEY = "local-development-only-change-me"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30

# Password hashing
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")

# Database connection
def get_db_connection():
    database_url = os.getenv("DATABASE_URL")
    if database_url:
        return psycopg2.connect(database_url, cursor_factory=RealDictCursor)

    return psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        database=os.getenv("DB_NAME", "finance_tracker"),
        user=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD", "postgres"),
        cursor_factory=RealDictCursor
    )

# Groq client
groq_api_key = os.getenv("GROQ_API_KEY")
groq_client = Groq(api_key=groq_api_key) if groq_api_key else None
GROQ_MODEL = os.getenv("GROQ_MODEL") or "openai/gpt-oss-120b"

def get_mailer():
    email_settings = {
        "MAIL_USERNAME": os.getenv("EMAIL_USERNAME"),
        "MAIL_PASSWORD": os.getenv("EMAIL_PASSWORD"),
        "MAIL_FROM": os.getenv("EMAIL_FROM"),
        "MAIL_SERVER": os.getenv("EMAIL_HOST"),
    }
    if not all(email_settings.values()):
        raise HTTPException(
            status_code=503,
            detail="Email recovery is not configured. Register a new account or configure the EMAIL_* variables.",
        )

    email_config = ConnectionConfig(
        **email_settings,
        MAIL_PORT=int(os.getenv("EMAIL_PORT", 587)),
        MAIL_STARTTLS=True,
        MAIL_SSL=False,
        USE_CREDENTIALS=True,
    )
    return FastMail(email_config)

# Simple in-memory CAPTCHA storage (in production, use Redis or similar)
captcha_store = {}

# Authentication helper functions
def verify_password(plain_password, hashed_password):
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password):
    return pwd_context.hash(password)

def build_rule_recommendations(transactions, income, expenses):
    category_totals = {}
    for transaction in transactions:
        if transaction["type"] == "Expense":
            category = transaction["category"]
            category_totals[category] = category_totals.get(category, 0) + float(transaction["amount"])

    recommendations = []
    income_value = float(income)
    expense_value = float(expenses)
    balance = income_value - expense_value

    if income_value > 0:
        savings_rate = balance / income_value
        if savings_rate < 0.1:
            recommendations.append(
                "Aim to keep at least 10% of income unspent by setting a weekly discretionary limit."
            )
        else:
            recommendations.append(
                f"Your current savings rate is about {savings_rate:.0%}; consider automating part of that balance into savings."
            )

    if category_totals:
        top_category, top_amount = max(category_totals.items(), key=lambda item: item[1])
        recommendations.append(
            f"{top_category} is your largest recorded expense category at ${top_amount:,.2f}; review it first for reductions."
        )

    if expense_value > income_value and income_value > 0:
        recommendations.append(
            "Recorded expenses exceed income. Pause nonessential purchases and review recurring commitments."
        )

    recommendations.append(
        "Review recurring transactions monthly so subscriptions and scheduled bills stay intentional."
    )

    return "\n\n".join(
        f"{index}. {text}" for index, text in enumerate(recommendations[:5], start=1)
    )

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=15)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

def get_current_user(token: str = Depends(oauth2_scheme)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception
    
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE username = %s", (username,))
    user = cur.fetchone()
    cur.close()
    conn.close()
    
    if user is None:
        raise credentials_exception
    return user

# Pydantic models
class TransactionBase(BaseModel):
    type: Literal["Income", "Expense"]
    amount: float = Field(gt=0, le=99999999.99)
    category: str = Field(min_length=1, max_length=50)
    date: date
    description: Optional[str] = Field(default=None, max_length=500)
    interval: Literal["weekly", "biweekly", "monthly", "yearly"] = "monthly"

class Transaction(TransactionBase):
    id: int

class RecurringTransaction(TransactionBase):
    id: int
    last_applied: date
    interval: str

class UserBase(BaseModel):
    username: str = Field(min_length=3, max_length=50, pattern=r"^[A-Za-z0-9_-]+$")
    email: str = Field(min_length=3, max_length=100)

class UserCreate(UserBase):
    password: str = Field(min_length=8, max_length=128)

class User(UserBase):
    id: int
    is_active: bool = True

class ForgotPasswordRequest(BaseModel):
    email: str
    captcha_id: Optional[str] = None
    captcha_answer: Optional[str] = None

class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str = Field(min_length=8, max_length=128)

class ForgotUsernameRequest(BaseModel):
    email: str
    captcha_id: Optional[str] = None
    captcha_answer: Optional[str] = None

class CaptchaResponse(BaseModel):
    question: str
    captcha_id: str

# Initialize database tables
@app.on_event("startup")
def startup():
    init_db()

def init_db():
    conn = get_db_connection()
    cur = conn.cursor()
    
    # Create users table
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id SERIAL PRIMARY KEY,
            username VARCHAR(50) UNIQUE NOT NULL,
            email VARCHAR(100) UNIQUE NOT NULL,
            hashed_password VARCHAR(255) NOT NULL,
            is_active BOOLEAN DEFAULT TRUE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    # Create transactions table with user_id
    cur.execute("""
        CREATE TABLE IF NOT EXISTS transactions (
            id SERIAL PRIMARY KEY,
            user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
            type VARCHAR(10) NOT NULL,
            amount DECIMAL(10, 2) NOT NULL,
            category VARCHAR(50) NOT NULL,
            date DATE NOT NULL,
            description TEXT
        )
    """)
    
    # Create recurring_transactions table with user_id
    cur.execute("""
        CREATE TABLE IF NOT EXISTS recurring_transactions (
            id SERIAL PRIMARY KEY,
            user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
            type VARCHAR(10) NOT NULL,
            amount DECIMAL(10, 2) NOT NULL,
            category VARCHAR(50) NOT NULL,
            date DATE NOT NULL,
            description TEXT,
            last_applied DATE NOT NULL,
            interval VARCHAR(20) NOT NULL DEFAULT 'monthly'
        )
    """)
    
    # Create password_reset_tokens table
    cur.execute("""
        CREATE TABLE IF NOT EXISTS password_reset_tokens (
            id SERIAL PRIMARY KEY,
            user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
            token VARCHAR(255) UNIQUE NOT NULL,
            expires_at TIMESTAMP NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    conn.commit()
    cur.close()
    conn.close()

# API Endpoints
@app.get("/")
def read_root():
    return {"message": "Finance Tracker API"}

@app.get("/health")
def health_check():
    return {"status": "ok"}

@app.get("/features")
def get_features():
    return {
        "email_recovery": all(
            os.getenv(name)
            for name in ("EMAIL_USERNAME", "EMAIL_PASSWORD", "EMAIL_FROM", "EMAIL_HOST")
        ),
        "groq_recommendations": groq_client is not None,
    }

@app.get("/captcha", response_model=CaptchaResponse)
@limiter.limit("30/hour")
def get_captcha(request: Request):
    """Generate a simple math CAPTCHA"""
    import random
    num1 = random.randint(1, 10)
    num2 = random.randint(1, 10)
    answer = num1 + num2
    captcha_id = secrets.token_hex(16)
    
    # Store the answer with expiration (5 minutes)
    captcha_store[captcha_id] = {
        "answer": str(answer),
        "expires_at": datetime.utcnow() + timedelta(minutes=5)
    }
    
    return {
        "question": f"What is {num1} + {num2}?",
        "captcha_id": captcha_id
    }

@app.post("/register")
@limiter.limit("5/hour")
def register(user: UserCreate, request: Request):
    if user.username.lower().startswith(DEMO_PREFIX) or user.email.lower().endswith("@demo.invalid"):
        raise HTTPException(status_code=400, detail="That username or email is reserved")

    conn = get_db_connection()
    cur = conn.cursor()
    
    # Check if username or email already exists
    cur.execute("SELECT id FROM users WHERE username = %s OR email = %s", (user.username, user.email))
    if cur.fetchone():
        cur.close()
        conn.close()
        raise HTTPException(status_code=400, detail="Username or email already registered")
    
    # Create new user
    hashed_password = get_password_hash(user.password)
    cur.execute(
        "INSERT INTO users (username, email, hashed_password) VALUES (%s, %s, %s) RETURNING id, username, email",
        (user.username, user.email, hashed_password)
    )
    new_user = cur.fetchone()
    conn.commit()
    cur.close()
    conn.close()
    
    return {"message": "User registered successfully", "user": new_user}

@app.post("/token")
@limiter.limit("10/minute")
def login(request: Request, form_data: OAuth2PasswordRequestForm = Depends()):
    conn = get_db_connection()
    cur = conn.cursor()
    
    cur.execute("SELECT * FROM users WHERE username = %s", (form_data.username,))
    user = cur.fetchone()
    cur.close()
    conn.close()
    
    if not user or not verify_password(form_data.password, user['hashed_password']):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": user['username']}, expires_delta=access_token_expires
    )
    
    return {"access_token": access_token, "token_type": "bearer"}

DEMO_PREFIX = "demo-"

def demo_transactions(today: date):
    """Three months of sample activity: (type, amount, category, date, description)."""
    rows = []
    for month in range(3):
        start = today - timedelta(days=30 * month)
        rows += [
            ("Income", 640.00, "Job", start - timedelta(days=2), "Campus job"),
            ("Expense", 11.99, "Bills", start - timedelta(days=4), "Music subscription"),
            ("Expense", 42.50 + 6 * month, "Dine out", start - timedelta(days=6), "Dinner with friends"),
            ("Expense", 25.00, "Gas/Fares", start - timedelta(days=9), "Transit card"),
            ("Expense", 58.20 - 9 * month, "Shopping", start - timedelta(days=13), "Toiletries"),
            ("Expense", 100.00, "Savings", start - timedelta(days=15), "Travel fund"),
            ("Expense", 18.75, "Entertainment", start - timedelta(days=20), "Movie night"),
        ]
    return rows

@app.post("/demo")
@limiter.limit("10/hour")
def start_demo(request: Request):
    """Create a private throwaway account with sample data and sign in to it."""
    username = DEMO_PREFIX + secrets.token_hex(6)
    today = date.today()
    conn = get_db_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            "DELETE FROM users WHERE username LIKE %s AND email LIKE %s AND created_at < NOW() - INTERVAL '1 day'",
            (DEMO_PREFIX + "%", "%@demo.invalid"),
        )
        cur.execute(
            "INSERT INTO users (username, email, hashed_password) VALUES (%s, %s, %s) RETURNING id",
            (username, f"{username}@demo.invalid", get_password_hash(secrets.token_urlsafe(24))),
        )
        user_id = cur.fetchone()["id"]
        cur.executemany(
            "INSERT INTO transactions (user_id, type, amount, category, date, description) VALUES (%s, %s, %s, %s, %s, %s)",
            [(user_id, *row) for row in demo_transactions(today)],
        )
        cur.execute(
            "INSERT INTO recurring_transactions (user_id, type, amount, category, date, description, last_applied, interval) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (user_id, "Expense", 11.99, "Bills", today, "Music subscription", today - timedelta(days=31), "monthly"),
        )
        conn.commit()
        cur.close()
    finally:
        conn.close()

    token = create_access_token(
        data={"sub": username}, expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    return {"access_token": token, "token_type": "bearer"}

@app.get("/users/me")
@limiter.limit("60/minute")
def read_users_me(request: Request, current_user: dict = Depends(get_current_user)):
    return {
        "id": current_user["id"],
        "username": current_user["username"],
        "email": current_user["email"],
        "is_active": current_user["is_active"],
    }

@app.get("/transactions", response_model=List[Transaction])
@limiter.limit("120/minute")
def get_transactions(request: Request, current_user: dict = Depends(get_current_user)):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM transactions WHERE user_id = %s ORDER BY date DESC", (current_user['id'],))
    transactions = cur.fetchall()
    cur.close()
    conn.close()
    return transactions

@app.post("/transactions", response_model=Transaction)
@limiter.limit("30/minute")
def create_transaction(
    transaction: TransactionBase,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO transactions (user_id, type, amount, category, date, description) VALUES (%s, %s, %s, %s, %s, %s) RETURNING *",
        (current_user['id'], transaction.type, transaction.amount, transaction.category, transaction.date, transaction.description)
    )
    new_transaction = cur.fetchone()
    conn.commit()
    cur.close()
    conn.close()
    return new_transaction

@app.delete("/transactions/{transaction_id}")
@limiter.limit("30/minute")
def delete_transaction(
    transaction_id: int,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM transactions WHERE id = %s AND user_id = %s RETURNING *", (transaction_id, current_user['id']))
    deleted = cur.fetchone()
    conn.commit()
    cur.close()
    conn.close()
    if not deleted:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return {"message": "Transaction deleted"}

@app.get("/recurring", response_model=List[RecurringTransaction])
@limiter.limit("60/minute")
def get_recurring_transactions(request: Request, current_user: dict = Depends(get_current_user)):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM recurring_transactions WHERE user_id = %s", (current_user['id'],))
    transactions = cur.fetchall()
    cur.close()
    conn.close()
    return transactions

@app.post("/recurring", response_model=RecurringTransaction)
@limiter.limit("20/minute")
def create_recurring_transaction(
    transaction: TransactionBase,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO recurring_transactions (user_id, type, amount, category, date, description, last_applied, interval) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING *",
        (current_user['id'], transaction.type, transaction.amount, transaction.category, transaction.date, transaction.description, transaction.date, transaction.interval)
    )
    new_transaction = cur.fetchone()
    conn.commit()
    cur.close()
    conn.close()
    return new_transaction

@app.delete("/recurring/{transaction_id}")
@limiter.limit("20/minute")
def delete_recurring_transaction(
    transaction_id: int,
    request: Request,
    current_user: dict = Depends(get_current_user),
):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM recurring_transactions WHERE id = %s AND user_id = %s RETURNING *", (transaction_id, current_user['id']))
    deleted = cur.fetchone()
    conn.commit()
    cur.close()
    conn.close()
    if not deleted:
        raise HTTPException(status_code=404, detail="Recurring transaction not found")
    return {"message": "Recurring transaction deleted"}

@app.post("/apply-recurring")
@limiter.limit("10/hour")
def apply_recurring_transactions(request: Request, current_user: dict = Depends(get_current_user)):
    conn = get_db_connection()
    cur = conn.cursor()
    
    # Get user's recurring transactions
    cur.execute("SELECT * FROM recurring_transactions WHERE user_id = %s", (current_user['id'],))
    recurring = cur.fetchall()
    
    now = datetime.now()
    applied_count = 0
    
    # Interval days mapping
    interval_days = {
        'weekly': 7,
        'biweekly': 14,
        'monthly': 30,
        'yearly': 365
    }
    
    for trans in recurring:
        last_applied = datetime.strptime(str(trans['last_applied']), '%Y-%m-%d')
        interval = trans.get('interval', 'monthly')
        days_threshold = interval_days.get(interval, 30)
        
        if (now - last_applied).days >= days_threshold:
            # Create new transaction
            cur.execute(
                "INSERT INTO transactions (user_id, type, amount, category, date, description) VALUES (%s, %s, %s, %s, %s, %s)",
                (current_user['id'], trans['type'], trans['amount'], trans['category'], str(now.date()), trans['description'])
            )
            # Update last_applied
            cur.execute(
                "UPDATE recurring_transactions SET last_applied = %s WHERE id = %s",
                (str(now.date()), trans['id'])
            )
            applied_count += 1
    
    conn.commit()
    cur.close()
    conn.close()
    
    return {"message": f"Applied {applied_count} recurring transactions"}

@app.get("/summary")
@limiter.limit("120/minute")
def get_summary(request: Request, current_user: dict = Depends(get_current_user)):
    conn = get_db_connection()
    cur = conn.cursor()
    
    cur.execute("SELECT SUM(amount) FROM transactions WHERE type = 'Income' AND user_id = %s", (current_user['id'],))
    income = cur.fetchone()['sum'] or 0
    
    cur.execute("SELECT SUM(amount) FROM transactions WHERE type = 'Expense' AND user_id = %s", (current_user['id'],))
    expenses = cur.fetchone()['sum'] or 0
    
    cur.close()
    conn.close()
    
    return {
        "income": float(income),
        "expenses": float(expenses),
        "balance": float(income - expenses)
    }

@app.delete("/clear-all")
@limiter.limit("5/hour")
def clear_all_transactions(request: Request, current_user: dict = Depends(get_current_user)):
    conn = get_db_connection()
    cur = conn.cursor()
    
    cur.execute("DELETE FROM transactions WHERE user_id = %s", (current_user['id'],))
    cur.execute("DELETE FROM recurring_transactions WHERE user_id = %s", (current_user['id'],))
    
    conn.commit()
    cur.close()
    conn.close()
    
    return {"message": "All transactions cleared"}

@app.get("/recommendations")
@limiter.limit("10/hour")
def get_financial_recommendations(request: Request, current_user: dict = Depends(get_current_user)):
    # Get user's transaction data
    conn = get_db_connection()
    cur = conn.cursor()
    
    cur.execute("SELECT type, amount, category, date, description FROM transactions WHERE user_id = %s ORDER BY date DESC LIMIT 50", (current_user['id'],))
    transactions = cur.fetchall()
    
    cur.execute("SELECT SUM(amount) FROM transactions WHERE type = 'Income' AND user_id = %s", (current_user['id'],))
    income = cur.fetchone()['sum'] or 0
    
    cur.execute("SELECT SUM(amount) FROM transactions WHERE type = 'Expense' AND user_id = %s", (current_user['id'],))
    expenses = cur.fetchone()['sum'] or 0
    
    cur.execute(
        """
        SELECT to_char(date, 'YYYY-MM') AS month,
               COALESCE(SUM(amount) FILTER (WHERE type = 'Income'), 0) AS income,
               COALESCE(SUM(amount) FILTER (WHERE type = 'Expense'), 0) AS expenses
        FROM transactions WHERE user_id = %s
        GROUP BY 1 ORDER BY 1 DESC LIMIT 12
        """,
        (current_user['id'],),
    )
    months = cur.fetchall()

    cur.close()
    conn.close()

    if not transactions:
        return {
            "recommendations": (
                "Add a few income and expense transactions to receive recommendations "
                "based on your spending patterns."
            ),
            "source": "rules",
        }

    if not groq_client:
        return {
            "recommendations": build_rule_recommendations(transactions, income, expenses),
            "source": "rules",
        }
    
    # Prepare transaction summary for the AI
    transaction_summary = f"""
    All-time totals (not monthly):
    Total Income: ${income}
    Total Expenses: ${expenses}
    Balance: ${income - expenses}

    Totals by month:
    """
    for m in months:
        transaction_summary += f"- {m['month']}: income ${m['income']}, expenses ${m['expenses']}\n"
    transaction_summary += "\nRecent Transactions:\n"
    
    for t in transactions:
        transaction_summary += f"- {t['type']}: ${t['amount']} ({t['category']}) on {t['date']}"
        if t['description']:
            transaction_summary += f" - {t['description']}"
        transaction_summary += "\n"
    
    # Get recommendations from Groq
    try:
        response = groq_client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": "You are a financial advisor. Provide specific, actionable advice based on the user's transaction data. Be concise and practical. Focus on helping them save money and make better financial decisions. Use the totals by month for any monthly figure, never the all-time totals. Write in plain text only: a one-sentence summary, then 3 to 5 numbered tips of one or two short sentences each, with a blank line between them. Do not use markdown, asterisks, tables, or HTML."
                },
                {
                    "role": "user",
                    "content": f"Based on my financial data, please provide 3-5 specific recommendations for being more financially responsible:\n{transaction_summary}"
                }
            ],
            temperature=0.7,
            max_tokens=1500
        )
        
        recommendations = response.choices[0].message.content
        if not recommendations:
            raise ValueError("Groq returned an empty response")
        # The page shows plain text, so drop any markdown bold the model still adds
        recommendations = recommendations.replace("**", "")
        return {"recommendations": recommendations, "source": "groq"}
    
    except Exception:
        logger.exception("Groq request failed; using rule-based recommendations")
        return {
            "recommendations": build_rule_recommendations(transactions, income, expenses),
            "source": "rules",
        }

@app.post("/forgot-password")
@limiter.limit("3/hour")
async def forgot_password(payload: ForgotPasswordRequest, request: Request):
    # Verify CAPTCHA (mandatory)
    if not payload.captcha_id or not payload.captcha_answer:
        raise HTTPException(status_code=400, detail="CAPTCHA is required")

    captcha_data = captcha_store.get(payload.captcha_id)
    if not captcha_data or captcha_data["expires_at"] < datetime.utcnow():
        raise HTTPException(status_code=400, detail="Invalid or expired CAPTCHA")
    if captcha_data["answer"] != payload.captcha_answer:
        raise HTTPException(status_code=400, detail="Incorrect CAPTCHA answer")
    # Remove used CAPTCHA
    del captcha_store[payload.captcha_id]

    conn = get_db_connection()
    cur = conn.cursor()

    # Check if email exists
    cur.execute("SELECT id, username, email FROM users WHERE email = %s", (payload.email,))
    user = cur.fetchone()
    cur.close()
    conn.close()

    if not user:
        # Don't reveal if email exists for security
        return {"message": "If the email exists, a password reset code has been sent"}

    fastapi_mail = get_mailer()

    # Generate reset code (6-digit numeric code)
    reset_code = ''.join([str(secrets.randbelow(10)) for _ in range(6)])
    expires_at = datetime.utcnow() + timedelta(hours=1)

    # Save token to database
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO password_reset_tokens (user_id, token, expires_at) VALUES (%s, %s, %s)",
        (user['id'], reset_code, expires_at)
    )
    conn.commit()
    cur.close()
    conn.close()

    # Send email with reset code
    try:
        frontend_url = os.getenv("FRONTEND_URL", "http://localhost:5173")
        message = MessageSchema(
            subject="Password Reset Request",
            recipients=[payload.email],
            body=f"""
            <html>
                <body>
                    <h2>Password Reset Request</h2>
                    <p>Hello {user['username']},</p>
                    <p>You have requested to reset your password. Use the following code to reset your password:</p>
                    <p style="font-size: 24px; font-weight: bold; letter-spacing: 2px;">{reset_code}</p>
                    <p>This code will expire in 1 hour.</p>
                    <p>Visit {frontend_url}/reset-password to enter your code and new password.</p>
                    <p>If you did not request this password reset, please ignore this email.</p>
                </body>
            </html>
            """,
            subtype="html"
        )
        await fastapi_mail.send_message(message)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to send email: {str(e)}")

    return {"message": "Password reset code has been sent to your email"}

@app.post("/reset-password")
@limiter.limit("10/hour")
def reset_password(payload: ResetPasswordRequest, request: Request):
    conn = get_db_connection()
    cur = conn.cursor()
    
    # Find valid token
    cur.execute(
        "SELECT user_id FROM password_reset_tokens WHERE token = %s AND expires_at > %s",
        (payload.token, datetime.utcnow())
    )
    token_data = cur.fetchone()
    
    if not token_data:
        cur.close()
        conn.close()
        raise HTTPException(status_code=400, detail="Invalid or expired token")
    
    # Update user password
    hashed_password = get_password_hash(payload.new_password)
    cur.execute(
        "UPDATE users SET hashed_password = %s WHERE id = %s",
        (hashed_password, token_data['user_id'])
    )
    
    # Delete used token
    cur.execute("DELETE FROM password_reset_tokens WHERE token = %s", (payload.token,))
    
    conn.commit()
    cur.close()
    conn.close()
    
    return {"message": "Password has been reset successfully"}

@app.post("/forgot-username")
@limiter.limit("3/hour")
async def forgot_username(payload: ForgotUsernameRequest, request: Request):
    # Verify CAPTCHA (mandatory)
    if not payload.captcha_id or not payload.captcha_answer:
        raise HTTPException(status_code=400, detail="CAPTCHA is required")

    captcha_data = captcha_store.get(payload.captcha_id)
    if not captcha_data or captcha_data["expires_at"] < datetime.utcnow():
        raise HTTPException(status_code=400, detail="Invalid or expired CAPTCHA")
    if captcha_data["answer"] != payload.captcha_answer:
        raise HTTPException(status_code=400, detail="Incorrect CAPTCHA answer")
    # Remove used CAPTCHA
    del captcha_store[payload.captcha_id]

    conn = get_db_connection()
    cur = conn.cursor()

    # Check if email exists
    cur.execute("SELECT username FROM users WHERE email = %s", (payload.email,))
    user = cur.fetchone()
    cur.close()
    conn.close()

    if not user:
        # Don't reveal if email exists for security
        return {"message": "If the email exists, your username has been sent"}

    fastapi_mail = get_mailer()

    # Send email with username
    try:
        message = MessageSchema(
            subject="Username Reminder",
            recipients=[payload.email],
            body=f"""
            <html>
                <body>
                    <h2>Username Reminder</h2>
                    <p>Hello,</p>
                    <p>Your username for the Finance Tracker is: <strong>{user['username']}</strong></p>
                    <p>If you did not request this information, please ignore this email.</p>
                </body>
            </html>
            """,
            subtype="html"
        )
        await fastapi_mail.send_message(message)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to send email: {str(e)}")

    return {"message": "Your username has been sent to your email"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
