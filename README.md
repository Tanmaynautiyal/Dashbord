# DevProductivity — Developer Productivity & AI Tools Hub

A modern, full-stack platform built for developers to discover, bookmark, and chat with AI tools, track learning roadmaps, take personalized daily quizzes, receive tech updates, and manage developer workflows.

---

## ⚡ Tech Stack

- **Backend**: FastAPI (Python 3.11), SQLAlchemy 2, PostgreSQL (Psycopg 3), Pydantic v2, optional Resend email, Argon2 / Pwdlib, PyJWT
- **Frontend**: React 18, Vite, TypeScript, Tailwind CSS, Framer Motion, TanStack Query, Lucide Icons, Recharts

---

## 🚀 Key Features

1. **Account Authentication**
   - Email and password sign-in with administrator-managed account creation and recovery.
   - Optional self-service registration and recovery using single-use codes delivered by Resend.
2. **AI Tools Catalog**
   - Curated directory of AI developer tools, chatbots, coding assistants, and agents.
   - Search, filter by category and pricing (Free, Freemium, Paid).
   - Interactive AI chatbot assistant for each tool.
3. **Learning & Productivity**
   - Daily learning focus with shuffled questions and personalized difficulty (Beginner, Intermediate, Advanced).
   - Real-time AI industry updates and notifications.
   - User bookmarks and activity history.
4. **Admin Dashboard**
   - Platform analytics, user growth, tool management, scraper integration, and activity logging.

---

## 🛠️ Getting Started

### Prerequisites
- Python 3.11+
- Node.js 24 LTS and npm
- PostgreSQL for production. Local development can use SQLite.

### Backend Setup
```bash
cd backend
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Copy example environment variables
cp .env.example .env
# Optionally configure Resend for self-service registration and recovery

# Run the backend server
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```
API Documentation will be available at `http://localhost:8000/docs`.

### Frontend Setup
```bash
cd frontend
npm ci
npm run dev
```
Open `http://localhost:3000` in your browser.

---

## 🔒 Security
- Passwords hashed using Argon2id.
- JWT-based authentication with Bearer tokens.
- Secure environment management (`.env` ignored in Git).

Review the [Render and Neon deployment guide](RENDER_DEPLOY.md) for production setup, admin provisioning, and credential rotation.
