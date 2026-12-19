from flask_login import UserMixin
from db import db

from models.security import (
    encrypt_email,
    decrypt_email,
    email_lookup_hash
)


class Role(db.Model):
    __tablename__ = "roles"

    id = db.Column(db.Integer, primary_key=True)

    name = db.Column(
        db.String(50),
        unique=True,
        nullable=False
    )

    description = db.Column(db.Text)

    # Связь роли с пользователями
    users = db.relationship(
        "User",
        back_populates="role"
    )


class User(db.Model, UserMixin):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)

    role_id = db.Column(
        db.Integer,
        db.ForeignKey("roles.id"),
        nullable=False
    )

    username = db.Column(
        db.String(100),
        unique=True,
        nullable=False
    )

    # Зашифрованная электронная почта
    email_encrypted = db.Column(
        db.Text,
        nullable=False
    )

    # HMAC-хеш электронной почты для поиска и проверки уникальности
    email_lookup_hash = db.Column(
        db.String(64),
        unique=True,
        nullable=False
    )

    # Получение расшифрованной электронной почты
    @property
    def email(self):
        return decrypt_email(self.email_encrypted)

    # Шифрование электронной почты перед сохранением
    @email.setter
    def email(self, value):
        self.email_encrypted = encrypt_email(value)
        self.email_lookup_hash = email_lookup_hash(value)

    password_hash = db.Column(
        db.String(255),
        nullable=False
    )

    is_active = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        server_default=db.func.current_timestamp()
    )

    # Связь пользователя с ролью
    role = db.relationship(
        "Role",
        back_populates="users"
    )