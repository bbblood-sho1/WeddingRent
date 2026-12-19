import os
import hashlib
import hmac

from cryptography.fernet import Fernet, InvalidToken


def get_fernet():
    key = os.getenv("EMAIL_ENCRYPTION_KEY")

    if not key:
        raise RuntimeError(
            "Не задан EMAIL_ENCRYPTION_KEY в файле .env"
        )

    try:
        return Fernet(key.encode("utf-8"))
    except (ValueError, TypeError):
        raise RuntimeError(
            "EMAIL_ENCRYPTION_KEY имеет неверный формат."
        )


def encrypt_email(email):
    if not email:
        return None

    normalized_email = email.strip().lower()

    encrypted = get_fernet().encrypt(
        normalized_email.encode("utf-8")
    )

    return encrypted.decode("utf-8")


def decrypt_email(encrypted_email):
    if not encrypted_email:
        return None

    try:
        decrypted = get_fernet().decrypt(
            encrypted_email.encode("utf-8")
        )

        return decrypted.decode("utf-8")

    except (InvalidToken, ValueError):
        raise RuntimeError(
            "Не удалось расшифровать электронную почту. "
            "Проверьте ключ шифрования."
        )


def email_lookup_hash(email):
    if not email:
        return None

    lookup_key = os.getenv("EMAIL_LOOKUP_KEY")

    if not lookup_key:
        raise RuntimeError(
            "Не задан EMAIL_LOOKUP_KEY в файле .env"
        )

    normalized_email = email.strip().lower()

    return hmac.new(
        lookup_key.encode("utf-8"),
        normalized_email.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()