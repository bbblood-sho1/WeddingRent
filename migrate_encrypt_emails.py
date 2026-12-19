from sqlalchemy import text

from app import app
from db import db
from models.security import encrypt_email, decrypt_email
from models.security import email_lookup_hash


def migrate_emails():
    with app.app_context():
        with db.engine.begin() as connection:

            # Проверяем наличие старого столбца email
            columns = {
                row[0]
                for row in connection.execute(
                    text("""
                        SELECT column_name
                        FROM information_schema.columns
                        WHERE table_name = 'users'
                    """)
                ).all()
            }

            if "email" not in columns:
                raise RuntimeError(
                    "Старый столбец email не найден. "
                    "Проверь состояние базы данных."
                )

            # Добавляем новые столбцы, если их ещё нет
            connection.execute(text("""
                ALTER TABLE users
                ADD COLUMN IF NOT EXISTS email_encrypted TEXT
            """))

            connection.execute(text("""
                ALTER TABLE users
                ADD COLUMN IF NOT EXISTS email_lookup_hash VARCHAR(64)
            """))

            # Получаем существующие адреса
            users = connection.execute(text("""
                SELECT id, email
                FROM users
                ORDER BY id
            """)).mappings().all()

            # Проверяем адреса и ищем совпадения
            seen_hashes = {}

            for user in users:
                email = (user["email"] or "").strip().lower()

                if not email:
                    raise RuntimeError(
                        f"У пользователя с ID {user['id']} "
                        "отсутствует электронная почта."
                    )

                digest = email_lookup_hash(email)

                if digest in seen_hashes:
                    raise RuntimeError(
                        "Найдены совпадающие адреса электронной почты "
                        f"у пользователей с ID {seen_hashes[digest]} "
                        f"и {user['id']}. Миграция остановлена."
                    )

                seen_hashes[digest] = user["id"]

            # Шифруем адреса и сохраняем их хеши для поиска
            for user in users:
                email = user["email"].strip().lower()

                connection.execute(
                    text("""
                        UPDATE users
                        SET email_encrypted = :encrypted,
                            email_lookup_hash = :lookup_hash
                        WHERE id = :user_id
                    """),
                    {
                        "encrypted": encrypt_email(email),
                        "lookup_hash": email_lookup_hash(email),
                        "user_id": user["id"]
                    }
                )

            # Проверяем возможность расшифровки каждого адреса
            updated_users = connection.execute(text("""
                SELECT id, email, email_encrypted, email_lookup_hash
                FROM users
                ORDER BY id
            """)).mappings().all()

            for user in updated_users:
                original = user["email"].strip().lower()
                decrypted = decrypt_email(user["email_encrypted"])

                if original != decrypted:
                    raise RuntimeError(
                        f"Ошибка проверки адреса пользователя ID {user['id']}."
                    )

                expected_hash = email_lookup_hash(original)

                if expected_hash != user["email_lookup_hash"]:
                    raise RuntimeError(
                        f"Ошибка проверки хеша пользователя ID {user['id']}."
                    )

            # Все проверки пройдены — делаем новые поля обязательными
            connection.execute(text("""
                ALTER TABLE users
                ALTER COLUMN email_encrypted SET NOT NULL
            """))

            connection.execute(text("""
                ALTER TABLE users
                ALTER COLUMN email_lookup_hash SET NOT NULL
            """))

            # Добавляем ограничение уникальности хешей
            constraint_exists = connection.execute(text("""
                SELECT 1
                FROM pg_constraint
                WHERE conname = 'uq_users_email_lookup_hash'
            """)).first()

            if not constraint_exists:
                connection.execute(text("""
                    ALTER TABLE users
                    ADD CONSTRAINT uq_users_email_lookup_hash
                    UNIQUE (email_lookup_hash)
                """))

            # Удаляем старый столбец с открытыми адресами
            connection.execute(text("""
                ALTER TABLE users
                DROP COLUMN email
            """))

            print(
                f"Миграция успешно завершена. "
                f"Обработано пользователей: {len(users)}"
            )


if __name__ == "__main__":
    try:
        migrate_emails()
    except Exception as error:
        print("Ошибка миграции:", error)
        raise