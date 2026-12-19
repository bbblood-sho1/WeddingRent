
import secrets

from sqlalchemy import text

from app import app
from db import db
from models.security import (
    calculate_deposit_mac,
    verify_deposit_integrity
)


def migrate_deposits():
    with app.app_context():
        with db.engine.begin() as connection:

            # Проверяем наличие таблицы и её столбцов
            columns = {
                row[0]
                for row in connection.execute(text("""
                    SELECT column_name
                    FROM information_schema.columns
                    WHERE table_schema = current_schema()
                      AND table_name = 'dresses'
                """)).all()
            }

            if not columns or "deposit_amount" not in columns:
                raise RuntimeError(
                    "Таблица dresses или поле deposit_amount не найдены."
                )

            # Добавляем новые столбцы
            connection.execute(text("""
                ALTER TABLE dresses
                ADD COLUMN IF NOT EXISTS
                deposit_integrity_nonce VARCHAR(64)
            """))

            connection.execute(text("""
                ALTER TABLE dresses
                ADD COLUMN IF NOT EXISTS
                deposit_integrity_mac VARCHAR(64)
            """))

            # Получаем все существующие платья
            dresses = connection.execute(text("""
                SELECT
                    id,
                    deposit_amount,
                    deposit_integrity_nonce,
                    deposit_integrity_mac
                FROM dresses
                ORDER BY id
            """)).mappings().all()

            # Подготавливаем контрольные подписи
            for dress in dresses:
                nonce = dress["deposit_integrity_nonce"]
                mac = dress["deposit_integrity_mac"]

                if nonce and mac:
                    if not verify_deposit_integrity(
                        dress["deposit_amount"],
                        nonce,
                        mac
                    ):
                        raise RuntimeError(
                            f"Нарушена целостность залога "
                            f"платья ID {dress['id']}."
                        )

                    continue

                if nonce or mac:
                    raise RuntimeError(
                        f"Неполные данные подписи платья ID {dress['id']}."
                    )

                nonce = secrets.token_hex(32)

                mac = calculate_deposit_mac(
                    dress["deposit_amount"],
                    nonce
                )

                connection.execute(
                    text("""
                        UPDATE dresses
                        SET deposit_integrity_nonce = :nonce,
                            deposit_integrity_mac = :mac
                        WHERE id = :dress_id
                    """),
                    {
                        "nonce": nonce,
                        "mac": mac,
                        "dress_id": dress["id"]
                    }
                )

            # Повторно проверяем все подписи
            updated_dresses = connection.execute(text("""
                SELECT
                    id,
                    deposit_amount,
                    deposit_integrity_nonce,
                    deposit_integrity_mac
                FROM dresses
                ORDER BY id
            """)).mappings().all()

            for dress in updated_dresses:
                if not verify_deposit_integrity(
                    dress["deposit_amount"],
                    dress["deposit_integrity_nonce"],
                    dress["deposit_integrity_mac"]
                ):
                    raise RuntimeError(
                        f"Проверка подписи не пройдена "
                        f"для платья ID {dress['id']}."
                    )

            # Проверяем отсутствие отрицательных залогов
            negative_count = connection.execute(text("""
                SELECT COUNT(*)
                FROM dresses
                WHERE deposit_amount < 0
            """)).scalar_one()

            if negative_count:
                raise RuntimeError(
                    "Обнаружены отрицательные суммы залогов."
                )

            # Новые поля делаем обязательными
            connection.execute(text("""
                ALTER TABLE dresses
                ALTER COLUMN deposit_integrity_nonce SET NOT NULL
            """))

            connection.execute(text("""
                ALTER TABLE dresses
                ALTER COLUMN deposit_integrity_mac SET NOT NULL
            """))

            # Уникальность идентификаторов подписей
            constraint_exists = connection.execute(text("""
                SELECT 1
                FROM pg_constraint
                WHERE conname = 'uq_dresses_deposit_nonce'
            """)).first()

            if not constraint_exists:
                connection.execute(text("""
                    ALTER TABLE dresses
                    ADD CONSTRAINT uq_dresses_deposit_nonce
                    UNIQUE (deposit_integrity_nonce)
                """))

            # Ограничение на отрицательную сумму
            check_exists = connection.execute(text("""
                SELECT 1
                FROM pg_constraint
                WHERE conname = 'ck_dresses_deposit_nonnegative'
            """)).first()

            if not check_exists:
                connection.execute(text("""
                    ALTER TABLE dresses
                    ADD CONSTRAINT ck_dresses_deposit_nonnegative
                    CHECK (deposit_amount >= 0)
                """))

            print(
                "Миграция успешно завершена. "
                f"Обработано платьев: {len(updated_dresses)}"
            )


if __name__ == "__main__":
    try:
        migrate_deposits()
    except Exception as error:
        print("Ошибка миграции:", error)
        raise
