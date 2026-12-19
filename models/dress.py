import secrets

from db import db
from sqlalchemy import event, inspect

from models.security import (
    calculate_deposit_mac,
    verify_deposit_integrity
)


class Dress(db.Model):
    __tablename__ = "dresses"

    id = db.Column(db.Integer, primary_key=True)

    name = db.Column(
        db.String(150),
        nullable=False
    )

    description = db.Column(db.Text)

    size = db.Column(
        db.String(20),
        nullable=False
    )

    image_filename = db.Column(
        db.String(255),
        nullable=True
    )

    rental_price = db.Column(
        db.Numeric(10, 2),
        nullable=False
    )

    deposit_amount = db.Column(
        db.Numeric(10, 2),
        nullable=False
    )

    deposit_integrity_nonce = db.Column(
        db.String(64),
        nullable=False
    )

    deposit_integrity_mac = db.Column(
        db.String(64),
        nullable=False
    )

    status = db.Column(
        db.String(30),
        nullable=False,
        default="available"
    )

    condition_description = db.Column(db.Text)

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        server_default=db.func.current_timestamp()
    )

    def check_deposit_integrity(self):
        return verify_deposit_integrity(
            self.deposit_amount,
            self.deposit_integrity_nonce,
            self.deposit_integrity_mac
        )


# Проверка подписи при загрузке платья из БД
@event.listens_for(Dress, "load")
def verify_deposit_after_load(target, context):

    if not target.check_deposit_integrity():
        raise ValueError(
            f"Нарушена целостность залога платья ID {target.id}!"
        )


# Создание подписи при добавлении нового платья
@event.listens_for(Dress, "before_insert")
def sign_deposit_before_insert(mapper, connection, target):

    nonce = secrets.token_hex(32)

    target.deposit_integrity_nonce = nonce

    target.deposit_integrity_mac = calculate_deposit_mac(
        target.deposit_amount,
        nonce
    )


# Проверка старой подписи и формирование новой при обновлении
@event.listens_for(Dress, "before_update")
def sign_deposit_before_update(mapper, connection, target):

    state = inspect(target)

    amount_history = state.attrs.deposit_amount.history

    if amount_history.has_changes():

        # Получаем прежнюю сумму залога
        if not amount_history.deleted:
            raise ValueError(
                "Не удалось получить прежнюю сумму залога."
            )

        old_amount = amount_history.deleted[0]

        # Проверяем прежнюю подпись
        if not verify_deposit_integrity(
            old_amount,
            target.deposit_integrity_nonce,
            target.deposit_integrity_mac
        ):
            raise ValueError(
                "Обнаружено нарушение целостности залога!"
            )

        # Подписываем новую сумму
        nonce = secrets.token_hex(32)

        target.deposit_integrity_nonce = nonce

        target.deposit_integrity_mac = calculate_deposit_mac(
            target.deposit_amount,
            nonce
        )

    else:

        # Проверяем подпись, даже если изменяются другие поля
        if not target.check_deposit_integrity():
            raise ValueError(
                "Обнаружено нарушение целостности залога!"
            )