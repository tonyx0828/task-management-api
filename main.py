"""
Task Management API
FastAPI + PostgreSQL + Redis + JWT Authentication
"""

from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime, timedelta
import hashlib
import jwt
import redis
import psycopg2
from psycopg2.extras import RealDictCursor
import os
from contextlib import asynccontextmanager

# Config
SECRET_KEY = "your-secret-key-change-in-production"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30

# Database config
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://user:password@db:5432/taskdb")

# Redis config
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379")


# Pydantic models
class TaskBase(BaseModel):
    title: str
    description: Optional[str] = None
    completed: bool = False


class TaskCreate(TaskBase):
    pass


class Task(TaskBase):
    id: int
    user_id: int
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class User(BaseModel):
    id: int
    username: str
    email: Optional[str] = None

    class Config:
        from_attributes = True


class Token(BaseModel):
    access_token: str
    token_type: str


class UserCreate(BaseModel):
    username: str
    password: str
    email: Optional[str] = None


# OAuth2 scheme
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")


# Database connection
def get_db():
    conn = psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)
    try:
        yield conn
    finally:
        conn.close()


# Redis connection
def get_redis():
    r = redis.from_url(REDIS_URL)
    try:
        yield r
    finally:
        r.close()


# Initialize database
def init_db():
    conn = psycopg2.connect(DATABASE_URL)
    cursor = conn.cursor()
    
    # Create users table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id SERIAL PRIMARY KEY,
            username VARCHAR(50) UNIQUE NOT NULL,
            password_hash VARCHAR(256) NOT NULL,
            email VARCHAR(100),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    # Create tasks table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id SERIAL PRIMARY KEY,
            user_id INTEGER REFERENCES users(id),
            title VARCHAR(200) NOT NULL,
            description TEXT,
            completed BOOLEAN DEFAULT FALSE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    conn.commit()
    cursor.close()
    conn.close()


# Password hashing
def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return hash_password(plain_password) == hashed_password


# JWT token
def create_access_token(data: dict, expires_delta: timedelta = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=15)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt


# Get current user
def get_current_user(token: str = Depends(oauth2_scheme), db = Depends(get_db)):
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
    except jwt.JWTError:
        raise credentials_exception
    
    cursor = db.cursor()
    cursor.execute("SELECT * FROM users WHERE username = %s", (username,))
    user = cursor.fetchone()
    if user is None:
        raise credentials_exception
    return user


# Cache tasks in Redis
def cache_tasks(user_id: int, tasks: List[dict], redis_client):
    key = f"tasks:{user_id}"
    # Convert datetime to string for JSON serialization
    for task in tasks:
        if task.get('created_at'):
            task['created_at'] = task['created_at'].isoformat()
        if task.get('updated_at'):
            task['updated_at'] = task['updated_at'].isoformat()
    redis_client.set(key, str(tasks), ex=300)  # Cache for 5 minutes


def get_cached_tasks(user_id: int, redis_client):
    key = f"tasks:{user_id}"
    cached = redis_client.get(key)
    return cached


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    init_db()
    yield
    # Shutdown
    pass


app = FastAPI(title="Task Management API", version="1.0.0", lifespan=lifespan)


# Auth endpoints
@app.post("/register", status_code=201)
def register(user: UserCreate, db = Depends(get_db)):
    cursor = db.cursor()
    password_hash = hash_password(user.password)
    try:
        cursor.execute(
            "INSERT INTO users (username, password_hash, email) VALUES (%s, %s, %s) RETURNING id, username, email",
            (user.username, password_hash, user.email)
        )
        db.commit()
        return {"message": "User created successfully"}
    except psycopg2.IntegrityError:
        raise HTTPException(status_code=400, detail="Username already exists")
    finally:
        cursor.close()


@app.post("/token", response_model=Token)
def login(form_data: OAuth2PasswordRequestForm = Depends(), db = Depends(get_db)):
    cursor = db.cursor()
    cursor.execute("SELECT * FROM users WHERE username = %s", (form_data.username,))
    user = cursor.fetchone()
    cursor.close()
    
    if not user or not verify_password(form_data.password, user['password_hash']):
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


# Task endpoints
@app.get("/tasks", response_model=List[Task])
def get_tasks(
    current_user = Depends(get_current_user),
    db = Depends(get_db),
    redis_client = Depends(get_redis)
):
    # Check cache first
    cached = get_cached_tasks(current_user['id'], redis_client)
    
    cursor = db.cursor(cursor_factory=RealDictCursor)
    cursor.execute(
        "SELECT * FROM tasks WHERE user_id = %s ORDER BY created_at DESC",
        (current_user['id'],)
    )
    tasks = cursor.fetchall()
    cursor.close()
    
    # Cache results
    cache_tasks(current_user['id'], tasks, redis_client)
    
    return tasks


@app.post("/tasks", response_model=Task, status_code=201)
def create_task(
    task: TaskCreate,
    current_user = Depends(get_current_user),
    db = Depends(get_db),
    redis_client = Depends(get_redis)
):
    cursor = db.cursor(cursor_factory=RealDictCursor)
    cursor.execute(
        """INSERT INTO tasks (user_id, title, description, completed) 
           VALUES (%s, %s, %s, %s) RETURNING *""",
        (current_user['id'], task.title, task.description, task.completed)
    )
    db.commit()
    new_task = cursor.fetchone()
    cursor.close()
    
    # Invalidate cache
    redis_client.delete(f"tasks:{current_user['id']}")
    
    return new_task


@app.get("/tasks/{task_id}", response_model=Task)
def get_task(
    task_id: int,
    current_user = Depends(get_current_user),
    db = Depends(get_db)
):
    cursor = db.cursor(cursor_factory=RealDictCursor)
    cursor.execute(
        "SELECT * FROM tasks WHERE id = %s AND user_id = %s",
        (task_id, current_user['id'])
    )
    task = cursor.fetchone()
    cursor.close()
    
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    
    return task


@app.put("/tasks/{task_id}", response_model=Task)
def update_task(
    task_id: int,
    task: TaskCreate,
    current_user = Depends(get_current_user),
    db = Depends(get_db),
    redis_client = Depends(get_redis)
):
    cursor = db.cursor(cursor_factory=RealDictCursor)
    cursor.execute(
        """UPDATE tasks SET title = %s, description = %s, completed = %s, updated_at = CURRENT_TIMESTAMP
           WHERE id = %s AND user_id = %s RETURNING *""",
        (task.title, task.description, task.completed, task_id, current_user['id'])
    )
    db.commit()
    updated_task = cursor.fetchone()
    cursor.close()
    
    if updated_task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    
    # Invalidate cache
    redis_client.delete(f"tasks:{current_user['id']}")
    
    return updated_task


@app.delete("/tasks/{task_id}", status_code=204)
def delete_task(
    task_id: int,
    current_user = Depends(get_current_user),
    db = Depends(get_db),
    redis_client = Depends(get_redis)
):
    cursor = db.cursor()
    cursor.execute(
        "DELETE FROM tasks WHERE id = %s AND user_id = %s",
        (task_id, current_user['id'])
    )
    db.commit()
    cursor.close()
    
    # Invalidate cache
    redis_client.delete(f"tasks:{current_user['id']}")
    
    return None


@app.get("/health")
def health_check():
    return {"status": "healthy", "service": "Task Management API"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
