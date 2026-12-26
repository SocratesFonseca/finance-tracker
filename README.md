# Personal Finance Tracker

### Overview
#### This finance tracker solves the problem of losing track of your money. By allowing for categories in expenditures and income, users can target specific issues in unhealthy spending. 

### Live Demo: 
### https://finance-tracker-sf.vercel.app
### Highlights
- Transactions can be recurring (weekly, biweekly, monthly, etc.)
- Summary of transactions including income, expenses, and current balance 
- One-click demo with sample data, no account needed
- Authentication
- AI financial recommendations

### Tech Stack
#### Frontend - React
#### Backend - FastAPI (Python)
#### Database - PostgreSQL
#### AI - Groq API
#### Containerization - Docker

## To run locally with Docker:

### Prerequisites:
- Docker and Docker Compose installed
- Git installed

### Quick Start (Basic functionality):
```bash
# Clone the repository
git clone <your-repo-url>
cd finance-tracker

# Start the application (works with default settings)
docker compose up --build

# Access the application
# Frontend: http://localhost:5173
# Backend API: http://localhost:8000
```

On first launch, choose **Register** on the login screen and create a new account.

To reset all local accounts and their transactions:
```bash
docker compose up -d postgres
docker compose exec postgres psql -U postgres -d finance_tracker -c "TRUNCATE users RESTART IDENTITY CASCADE;"
```

### Full Setup (with email and AI features):
```bash
# Clone the repository
git clone <your-repo-url>
cd finance-tracker

# Copy environment variables template
cp .env.example .env

# Edit .env and configure the following:
# - SECRET_KEY: Generate a random string (required for JWT tokens)
# - EMAIL_USERNAME/EMAIL_PASSWORD: For password reset (Gmail App Password recommended)
# - GROQ_API_KEY: For AI recommendations (get from https://console.groq.com/)

# Start the application
docker compose up --build
```

### Environment Variables:
The application will work with default settings, but for full functionality configure:
- **SECRET_KEY**: Required for JWT authentication (generate a random string)
- **EMAIL_* variables**: Required for password reset and username recovery features
- **GROQ_API_KEY**: Optional - required for AI financial recommendations
- **FRONTEND_URL**: Auto-set to http://localhost:5173 for Docker
- **REACT_APP_LIVE_API_URL**: Backend URL for the React frontend (leave unset on Vercel)
- **DATABASE_URL**: Hosted PostgreSQL connection string
- **GROQ_MODEL**: Optional - overrides the default Groq model

### Free Deployment:
The React frontend and the FastAPI backend run in one Vercel project (Hobby
plan), with a free Neon PostgreSQL database. `api/index.py` serves the backend
under `/api`, and `vercel.json` holds the build settings.

1. In the Vercel project, set **Root Directory** to the repository root (leave it blank).
2. Open the project's **Storage** tab, create a free Neon database, and connect it.
   This adds `DATABASE_URL` for you.
3. Optionally add `GROQ_API_KEY` for AI recommendations, and `SECRET_KEY` to set
   your own token signing key (otherwise one is derived from `DATABASE_URL`).
4. Redeploy. Tables are created automatically on the first request.

Email recovery stores its security check in memory, so it is only reliable on a
single long-running server such as the Docker setup.

## License
### MIT
