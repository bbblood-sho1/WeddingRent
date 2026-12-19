import secrets
import random

from datetime import datetime, timedelta

from app import app
from db import db

from models.user import User, Role
from models.auth import hash_password
from models.security import email_lookup_hash

from models.dress import Dress
from models.fitting_appointment import FittingAppointment


TARGET_COUNT = 5000
TEST_MARKER = "TEST_DATA:"
TEST_USERNAME_PREFIX = "test_client_"


def create_test_clients():
    """Создаёт отдельные тестовые аккаунты клиентов."""

    client_role = Role.query.filter_by(name="client").first()

    if client_role is None:
        raise RuntimeError("Роль client не найдена.")

    clients = []

    for number in range(1, 11):
        username = f"{TEST_USERNAME_PREFIX}{number:02d}"
        email = f"test-client-{number:02d}@example.test"

        user = User.query.filter_by(username=username).first()

        if user is None:
            email_hash = email_lookup_hash(email)

            existing_email = User.query.filter_by(
                email_lookup_hash=email_hash
            ).first()

            if existing_email:
                raise RuntimeError(
                    f"Тестовая почта {email} уже используется."
                )

            user = User(
                username=username,
                email=email,
                password_hash=hash_password(
                    secrets.token_urlsafe(32)
                ),
                role_id=client_role.id
            )

            db.session.add(user)

        elif user.role_id != client_role.id:
            raise RuntimeError(
                f"Аккаунт {username} имеет неправильную роль."
            )

        clients.append(user)

    db.session.commit()

    return clients


def generate_data():
    with app.app_context():

        dresses = Dress.query.all()

        if not dresses:
            raise RuntimeError(
                "В каталоге нет платьев. "
                "Сначала добавь хотя бы одно платье."
            )

        clients = create_test_clients()

        # Проверяем, сколько тестовых заявок уже существует.
        existing_count = FittingAppointment.query.filter(
            FittingAppointment.comment.like(
                f"{TEST_MARKER}%"
            )
        ).count()

        if existing_count >= TARGET_COUNT:
            print(
                f"Тестовые данные уже созданы: {existing_count}"
            )
            return

        missing_count = TARGET_COUNT - existing_count

        statuses = [
            "pending",
            "confirmed",
            "cancelled"
        ]

        today = datetime.now()
        appointments = []

        for number in range(
            existing_count + 1,
            TARGET_COUNT + 1
        ):

            client = random.choice(clients)
            dress = random.choice(dresses)

            created_at = today - timedelta(
                days=random.randint(0, 365)
            )

            appointment_date = created_at + timedelta(
                days=random.randint(1, 45)
            )

            appointment = FittingAppointment(
                user_id=client.id,
                dress_id=dress.id,
                appointment_date=appointment_date,
                comment=f"{TEST_MARKER} {number:05d}",
                status=random.choice(statuses),
                created_at=created_at
            )

            appointments.append(appointment)

        try:
            db.session.add_all(appointments)
            db.session.commit()

            print("Генерация завершена!")
            print(f"Всего тестовых заявок: {TARGET_COUNT}")
            print(f"Добавлено новых записей: {missing_count}")

        except Exception:
            db.session.rollback()
            raise


if __name__ == "__main__":
    try:
        generate_data()
    except Exception as error:
        print("Ошибка:", error)
        raise