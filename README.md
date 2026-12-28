# CFRSI – Future Ready Skilling and Innovation Portal

A Flask and Supabase-powered student registration and administration portal.

## Features

- Responsive CFRSI landing page.
- AI and ML program pages.
- Student registration with server-side validation.
- Duplicate email and mobile protection.
- PDF resume validation.
- Unique registration IDs.
- Student login and dashboard.
- Admin dashboard and announcements.

## Technology Stack

- Python
- Flask
- Supabase PostgreSQL
- HTML, CSS and JavaScript

## Setup

1. Clone the repository.
2. Install dependencies:

   pip install -r requirements.txt

3. Create a `.env` file using the configuration below:

   DATABASE_URL=your_supabase_database_url

4. Start the application:

   python app.py

## Security

Never commit `.env` files, database passwords, or Supabase secret keys.
