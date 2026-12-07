from decimal import Decimal
import uuid
from db import open_pool, close_pool
from banking import create_account, get_account, list_accounts, transfer, get_total_balance


def main():
    open_pool()
    try:
        while True:
            print("\n--- Banking CLI ---")
            print("1. Create account")
            print("2. List accounts")
            print("3. Transfer money")
            print("4. Check total system balance")
            print("5. Exit")
            choice = input("Choose (1-5): ").strip()

            if choice == "1":
                name = input("Owner name: ").strip()
                bal = Decimal(input("Initial balance: ").strip())
                acc = create_account(name, bal)
                print("Created:", acc)

            elif choice == "2":
                for acc in list_accounts():
                    print(f"  {acc['id']} | {acc['name']} | ${acc['balance']}")

            elif choice == "3":
                src = input("From account ID: ").strip()
                dst = input("To account ID: ").strip()
                amt = Decimal(input("Amount: ").strip())
                key = input("Idempotency key (Enter to auto-generate): ").strip() or str(uuid.uuid4())
                try:
                    res = transfer(src, dst, amt, key)
                    print("Transfer result:", res)
                except ValueError as e:
                    print("Transfer rejected:", e)

            elif choice == "4":
                print("Total balance across all accounts:", get_total_balance())

            elif choice == "5":
                break
    finally:
        close_pool()


if __name__ == "__main__":
    main()