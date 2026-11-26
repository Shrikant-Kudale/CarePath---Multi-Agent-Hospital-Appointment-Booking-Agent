"""CLI tool to securely provision administrator accounts.

Usage:
    python create_admin.py --name "Dr. Hospital Admin" --email "admin@hospital.org" --password "AdminPass123!"
    python create_admin.py  (Interactive mode)
"""
import argparse
import getpass
import sys
import os

from dotenv import load_dotenv
load_dotenv()

import db
import auth


def main():
    parser = argparse.ArgumentParser(description="Secure Hospital AI Administrator Provisioning CLI")
    parser.add_argument("--name", help="Administrator Full Name", default=None)
    parser.add_argument("--email", help="Administrator Email Address", default=None)
    parser.add_argument("--password", help="Administrator Password (at least 8 chars, 1 letter, 1 number)", default=None)
    parser.add_argument("--db", help="Target MongoDB Database Name", default=None)

    args = parser.parse_args()

    target_db = args.db or os.getenv("MONGODB_DB", "hospital_agent")
    print(f"\n=======================================================")
    print(f"HOSPITAL AI - SECURE ADMINISTRATOR PROVISIONING")
    print(f"Target Database: {target_db}")
    print(f"=======================================================\n")

    db.init_db(target_db)

    name = args.name
    if not name:
        name = input("Enter Administrator Full Name [Hospital Admin]: ").strip() or "Hospital Admin"

    email = args.email
    if not email:
        email = input("Enter Administrator Email: ").strip()

    if not auth.is_valid_email(email):
        print(f"Error: Invalid email format '{email}'. Aborting.")
        sys.exit(1)

    password = args.password
    if not password:
        password = getpass.getpass("Enter Secure Password: ")
        confirm_pass = getpass.getpass("Confirm Secure Password: ")
        if password != confirm_pass:
            print("Error: Passwords do not match. Aborting.")
            sys.exit(1)

    ok, msg, user = auth.create_admin_user(name, email, password, db_name=target_db)
    if ok:
        print(f"\nSUCCESS: Administrator created successfully!")
        print(f"  * User ID : #{user['id']}")
        print(f"  * Name    : {user['name']}")
        print(f"  * Email   : {user['email']}")
        print(f"  * Role    : {user['role']}\n")
    else:
        print(f"\nFAILURE: {msg}\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
