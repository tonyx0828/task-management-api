# Task Management API

A RESTful API for task management with authentication.

## Tech Stack

- **FastAPI** - Modern Python web framework
- **PostgreSQL** - Primary database
- **Redis** - Caching layer
- **JWT** - Authentication
- **Docker** - Containerized deployment

## Features

- User registration and login (JWT auth)
- Full CRUD operations for tasks
- Redis caching for better performance
- PostgreSQL database for persistence
- Docker Compose for easy setup

## Quick Start

### Local Development

```bash
# Install dependencies
pip install -r requirements.txt

# Run with Docker Compose
docker-compose up --build
```

### Docker Only

```bash
# Build and run
docker build -t task-management-api .
docker run -p 8000:8000 task-management-api
```

## API Endpoints

### Authentication

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/register` | Register new user |
| POST | `/token` | Login and get JWT token |

### Tasks

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/tasks` | Get all tasks |
| POST | `/tasks` | Create new task |
| GET | `/tasks/{id}` | Get task by ID |
| PUT | `/tasks/{id}` | Update task |
| DELETE | `/tasks/{id}` | Delete task |

### Health

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/health` | Health check |

## Example Usage

```bash
# Register a user
curl -X POST http://localhost:8000/register \
  -H "Content-Type: application/json" \
  -d '{"username": "john", "password": "secret", "email": "john@example.com"}'

# Login
curl -X POST http://localhost:8000/token \
  -d "username=john&password=secret"

# Get tasks (with token)
curl -X GET http://localhost:8000/tasks \
  -H "Authorization: Bearer YOUR_TOKEN"

# Create task
curl -X POST http://localhost:8000/tasks \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"title": "Learn FastAPI", "description": "Build a REST API"}'
```

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| DATABASE_URL | postgresql://user:password@db:5432/taskdb | PostgreSQL connection |
| REDIS_URL | redis://redis:6379 | Redis connection |

## License

MIT
