"""
Database Setup Script for World Bible Builder

This script applies all SQL migrations to your Supabase database.
Run this after setting up your Supabase project.

Usage:
    python scripts/setup_database.py

Requirements:
    - SUPABASE_URL and SUPABASE_SERVICE_KEY in .env
    - supabase-py installed
"""

import os
import sys
from pathlib import Path

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
from supabase import create_client

load_dotenv()


def get_migration_files():
    """Get all migration files in order."""
    migrations_dir = Path(__file__).parent.parent / "supabase" / "migrations"
    if not migrations_dir.exists():
        print(f"Error: Migrations directory not found: {migrations_dir}")
        sys.exit(1)
    
    files = sorted(migrations_dir.glob("*.sql"))
    return files


def apply_migration(client, migration_file: Path):
    """Apply a single migration file."""
    print(f"Applying: {migration_file.name}")
    
    sql = migration_file.read_text(encoding="utf-8")
    
    # Split by semicolons and execute each statement
    statements = [s.strip() for s in sql.split(";") if s.strip()]
    
    for statement in statements:
        if statement and not statement.startswith("--"):
            try:
                # Use raw SQL execution via Supabase
                client.postgrest.rpc("exec_sql", {"sql": statement}).execute()
            except Exception as e:
                # Some statements might fail if already applied
                print(f"  Warning: {str(e)[:100]}")
    
    print(f"  ✓ Applied {migration_file.name}")


def main():
    """Main setup function."""
    print("=" * 50)
    print("World Bible Builder - Database Setup")
    print("=" * 50)
    
    # Check environment
    supabase_url = os.getenv("SUPABASE_URL")
    supabase_key = os.getenv("SUPABASE_SERVICE_KEY")
    
    if not supabase_url or not supabase_key:
        print("Error: SUPABASE_URL and SUPABASE_SERVICE_KEY must be set in .env")
        sys.exit(1)
    
    print(f"\nConnecting to: {supabase_url}")
    
    # Create client
    client = create_client(supabase_url, supabase_key)
    
    # Get migrations
    migrations = get_migration_files()
    print(f"\nFound {len(migrations)} migration files:")
    for m in migrations:
        print(f"  - {m.name}")
    
    # Apply migrations
    print("\nApplying migrations...")
    for migration in migrations:
        apply_migration(client, migration)
    
    print("\n" + "=" * 50)
    print("Database setup complete!")
    print("=" * 50)
    print("\nNext steps:")
    print("1. Verify tables in Supabase Dashboard > Table Editor")
    print("2. Check RLS policies in Authentication > Policies")
    print("3. Start the backend: uvicorn app.main:app --reload")


if __name__ == "__main__":
    main()

