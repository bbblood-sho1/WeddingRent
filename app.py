import os
import uuid
from werkzeug.utils import secure_filename
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from flask import Flask, render_template, request, redirect, url_for, flash, abort
from flask_wtf.csrf import CSRFProtect
from db import db, get_database_url
from models.audit_service import log_action
from models.user import User, Role
from models.auth import register_user
from flask_login import login_user, logout_user, login_required, current_user
from models.login_manager import login_manager
from models.user import User
from models.auth import verify_password
from models.permissions import role_required
from models.dress import Dress
from models.fitting_appointment import FittingAppointment
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
import warnings
from flask_session import Session as FlaskSession

from PIL import Image, UnidentifiedImageError

# Создание приложения Flask
app = Flask(__name__)
# Ограничение количества запросов
limiter = Limiter(
    key_func=get_remote_address,
    app=app,
    storage_uri=os.getenv(
        "RATELIMIT_STORAGE_URI",
        "memory://"
    ),
    strategy="fixed-window"
)
# Обработка превышения количества запросов
@app.errorhandler(429)
def ratelimit_handler(error):
    return render_template("429.html"), 429
# Настройки загрузки фотографий платьев

UPLOAD_FOLDER = os.path.join(
    app.root_path, "static", "images"
)

ALLOWED_IMAGE_EXTENSIONS = {
    "jpg", "jpeg", "png", "webp"
}

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
# Секретный ключ для защиты сессий Flask
# Получаем секретный ключ из переменных окружения
SECRET_KEY = os.getenv("SECRET_KEY")

# Запрещаем запуск приложения без секретного ключа
if not SECRET_KEY:
    raise RuntimeError(
        "SECRET_KEY не задан. Проверьте файл .env."
    )

# Определяем среду выполнения
APP_ENV = os.getenv("APP_ENV", "development").lower()

# Настройки безопасности Flask
app.config["SECRET_KEY"] = SECRET_KEY

# Настройки безопасности пользовательских сессий
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

app.config["SESSION_COOKIE_SECURE"] = (
    os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true"
)
# Настройки серверного хранения сессий
app.config["SESSION_TYPE"] = "sqlalchemy"

# Используем существующее подключение к PostgreSQL
app.config["SESSION_SQLALCHEMY"] = db
app.config["SESSION_SQLALCHEMY_TABLE"] = "sessions"

# Срок действия сессии — 8 часов
app.config["SESSION_PERMANENT"] = True
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=8)

# Формат хранения данных сессии
app.config["SESSION_SERIALIZATION_FORMAT"] = "json"

# Очистка просроченных сессий примерно раз в 100 запросов
app.config["SESSION_CLEANUP_N_REQUESTS"] = 100
csrf = CSRFProtect(app)

# Настройка подключения к PostgreSQL
app.config["SQLALCHEMY_DATABASE_URI"] = get_database_url()
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

# Подключение SQLAlchemy к приложению
db.init_app(app)

# Подключение серверного хранения сессий в PostgreSQL
FlaskSession(app)

# Подключение Flask-Login
login_manager.init_app(app)
# Допустимые форматы изображений
ALLOWED_IMAGE_FORMATS = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".png": "PNG",
    ".webp": "WEBP"
}

# Максимальное разрешение изображения — 20 миллионов пикселей
MAX_IMAGE_PIXELS = 20_000_000


def validate_uploaded_image(uploaded_image):
    """Проверяет формат, целостность и размер изображения."""

    if not uploaded_image or not uploaded_image.filename:
        return False

    filename = secure_filename(uploaded_image.filename)
    extension = os.path.splitext(filename)[1].lower()

    expected_format = ALLOWED_IMAGE_FORMATS.get(extension)

    if expected_format is None:
        return False

    try:
        stream = uploaded_image.stream
        stream.seek(0)

        # Проверяем изображение и защиту от decompression bomb
        with warnings.catch_warnings():
            warnings.simplefilter(
                "error",
                Image.DecompressionBombWarning
            )

            with Image.open(stream) as image:

                # Проверяем настоящий формат файла
                if image.format != expected_format:
                    return False

                width, height = image.size

                # Проверяем допустимое разрешение
                if (
                    width < 1
                    or height < 1
                    or width * height > MAX_IMAGE_PIXELS
                ):
                    return False

                # Проверяем целостность файла
                image.verify()

            # После verify открываем файл повторно
            stream.seek(0)

            with Image.open(stream) as image:
                image.load()

        return True

    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning
    ):
        return False

    finally:
        uploaded_image.stream.seek(0)


# Загрузка пользователя из базы данных по его ID
@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


# Главная страница
@app.route("/")
def index():
    return render_template("index.html")


# Проверка подключения к базе данных
@app.route("/db-check")
@role_required("admin")
def db_check():
    try:
        with db.engine.connect() as connection:
            connection.exec_driver_sql("SELECT 1")

        return "Подключение к PostgreSQL успешно!"

    except Exception:
        app.logger.exception("Ошибка подключения к базе данных")
        return "Не удалось подключиться к базе данных.", 500

# Регистрация нового пользователя
@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")

        if len(username) < 3:
            flash("Логин должен содержать минимум 3 символа.")
            return redirect(url_for("register"))

        if len(password) < 12:
            flash("Пароль должен содержать минимум 12 символов.")
            return redirect(url_for("register"))

        success, message = register_user(
            username=username,
            email=email,
            password=password
        )

        flash(message)

        if success:
            return redirect(url_for("register"))

    return render_template("register.html")

# Вход пользователя в систему

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        # Ищем пользователя по логину
        user = User.query.filter_by(
            username=username
        ).first()

        # Проверяем пользователя и пароль
        if (
            user
            and user.is_active
            and verify_password(password, user.password_hash)
        ):
            login_user(user)

            # Записываем успешный вход в журнал
            log_action(
                action="LOGIN",
                entity_type="user",
                entity_id=user.id,
                details={
                    "message": "Пользователь вошёл в систему"
                }
            )

            flash("Вы успешно вошли в систему.")
            return redirect(url_for("index"))

        # Если данные неправильные
        flash("Неверный логин или пароль.")

    return render_template("login.html")
@limiter.limit("5 per minute", methods=["POST"])
def login():

    if request.method == "POST":

        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        # Ищем пользователя по логину
        user = User.query.filter_by(
            username=username
        ).first()

        # Проверяем существование, активность пользователя и пароль
        if (
            user
            and user.is_active
            and verify_password(password, user.password_hash)
        ):
            login_user(user)

            # Записываем успешный вход в журнал аудита
            log_action(
                action="LOGIN",
                entity_type="user",
                entity_id=user.id,
                details={
                    "message": "Пользователь вошёл в систему"
                }
            )

            flash("Вы успешно вошли в систему.")
            return redirect(url_for("index"))

        # Записываем неудачную попытку входа
        log_action(
            action="FAILED_LOGIN",
            entity_type="user",
            entity_id=user.id if user else None,
            details={
                "message": "Неудачная попытка входа"
            }
        )

        flash("Неверный логин или пароль.")

    return render_template("login.html")


# Выход пользователя из системы
@app.route("/logout", methods=["POST"])
@login_required
def logout():
    log_action(
        action="LOGOUT",
        entity_type="user",
        entity_id=current_user.id,
        details={"message": "Пользователь вышел из системы"}
    )
    logout_user()
    flash("Вы вышли из системы.")
    return redirect(url_for("index"))


# Личный кабинет клиента
@app.route("/client")
@role_required("client")
def client_dashboard():
    return "Личный кабинет клиента"



# Панель администратора
@app.route("/admin")
@role_required("admin")
def admin_dashboard():
    return "Панель администратора"


@app.route("/catalog")
def catalog():
    # Получаем параметры поиска и фильтрации
    search = request.args.get("search", "").strip()
    selected_size = request.args.get("size", "").strip()
    selected_status = request.args.get("status", "").strip()

    min_price_raw = request.args.get("min_price", "").strip()
    max_price_raw = request.args.get("max_price", "").strip()

    # Начальный запрос
    query = Dress.query

    # Поиск по названию платья
    if search:
        query = query.filter(Dress.name.ilike(f"%{search}%"))

    # Фильтр по размеру
    if selected_size:
        query = query.filter(Dress.size == selected_size)

    # Фильтр по статусу
    allowed_statuses = {
        "available",
        "rented",
        "maintenance"
    }

    if selected_status in allowed_statuses:
        query = query.filter(Dress.status == selected_status)

    # Проверка цен
    try:
        min_price = Decimal(min_price_raw) if min_price_raw else None
        max_price = Decimal(max_price_raw) if max_price_raw else None

        if (
            (min_price is not None and
             (not min_price.is_finite() or min_price < 0))
            or
            (max_price is not None and
             (not max_price.is_finite() or max_price < 0))
        ):
            raise ValueError

        if (
            min_price is not None
            and max_price is not None
            and min_price > max_price
        ):
            raise ValueError

    except (InvalidOperation, ValueError):
        flash("Проверьте указанный диапазон стоимости.")
        min_price = None
        max_price = None
        min_price_raw = ""
        max_price_raw = ""

    # Применяем ценовые фильтры
    if min_price is not None:
        query = query.filter(Dress.rental_price >= min_price)

    if max_price is not None:
        query = query.filter(Dress.rental_price <= max_price)

    # Получаем список размеров для фильтра
    sizes = [
        row[0]
        for row in db.session.query(Dress.size)
        .distinct()
        .order_by(Dress.size)
        .all()
    ]

        # Сортировка каталога
    sort_order = request.args.get("sort", "newest").strip()

    if sort_order == "price_asc":
        query = query.order_by(
            Dress.rental_price.asc(),
            Dress.id.asc()
        )

    elif sort_order == "price_desc":
        query = query.order_by(
            Dress.rental_price.desc(),
            Dress.id.desc()
        )

    elif sort_order == "name_asc":
        query = query.order_by(
            Dress.name.asc(),
            Dress.id.asc()
        )

    else:
        sort_order = "newest"
        query = query.order_by(
            Dress.created_at.desc(),
            Dress.id.desc()
        )

    dresses = query.all()

    return render_template(
        "catalog.html",
        sort_order=sort_order,
        dresses=dresses,
        search=search,
        selected_size=selected_size,
        selected_status=selected_status,
        min_price=min_price_raw,
        max_price=max_price_raw,
        sizes=sizes
    )


@app.route("/my-appointments")
@role_required("client")
def my_appointments():
    appointments = FittingAppointment.query.filter_by(
        user_id=current_user.id
    ).order_by(
        FittingAppointment.appointment_date.desc()
    ).all()

    return render_template(
        "my_appointments.html",
        appointments=appointments
    )
@app.route("/my-appointments/<int:appointment_id>/cancel", methods=["POST"])
@role_required("client")
def client_cancel_appointment(appointment_id):
    appointment = FittingAppointment.query.get_or_404(appointment_id)

    # Клиент может отменять только собственные заявки
    if appointment.user_id != current_user.id:
        abort(403)

    # Отменять можно только ожидающие заявки
    if appointment.status != "pending":
        flash("Эту заявку уже нельзя отменить.")
        return redirect(url_for("my_appointments"))

    appointment.status = "cancelled"
    db.session.commit()

    log_action(
        "CLIENT_CANCEL_APPOINTMENT",
        entity_type="fitting_appointment",
        entity_id=appointment.id
    )

    flash("Заявка успешно отменена.")
    return redirect(url_for("my_appointments"))


@app.route("/fitting/<int:dress_id>", methods=["GET", "POST"])
@role_required("client")
def fitting(dress_id):
    dress = Dress.query.get_or_404(dress_id)

    if request.method == "POST":
        date_value = request.form.get("appointment_date", "").strip()
        comment = request.form.get("comment", "").strip()

        # Ограничиваем длину комментария
        if len(comment) > 1000:
            flash("Комментарий не должен превышать 1000 символов.")
            return render_template("fitting.html", dress=dress)

        # Проверяем дату
        try:
            appointment_date = datetime.strptime(
                date_value,
                "%Y-%m-%dT%H:%M"
            )
        except (ValueError, TypeError):
            flash("Укажите корректную дату и время.")
            return render_template("fitting.html", dress=dress)

        if appointment_date <= datetime.now():
            flash("Выберите дату и время в будущем.")
            return render_template("fitting.html", dress=dress)

        # Проверяем доступность платья
        if dress.status != "available":
            flash("Это платье сейчас недоступно для примерки.")
            return redirect(url_for("catalog"))

        appointment = FittingAppointment(
            user_id=current_user.id,
            dress_id=dress.id,
            appointment_date=appointment_date,
            comment=comment
        )

        db.session.add(appointment)
        db.session.commit()

        log_action(
            action="CREATE_APPOINTMENT",
            entity_type="fitting_appointment",
            entity_id=appointment.id,
            details={
                "message": "Клиент создал заявку на примерку",
                "dress_id": dress.id
            }
        )

        flash("Заявка на примерку успешно отправлена!")
        return redirect(url_for("catalog"))

    return render_template("fitting.html", dress=dress)

@app.route("/manager")
@role_required("manager", "admin")
def manager_dashboard():
    total_dresses = Dress.query.count()

    total_appointments = FittingAppointment.query.count()

    pending_appointments = FittingAppointment.query.filter_by(
        status="pending"
    ).count()

    confirmed_appointments = FittingAppointment.query.filter_by(
        status="confirmed"
    ).count()

    return render_template(
        "manager_dashboard.html",
        total_dresses=total_dresses,
        total_appointments=total_appointments,
        pending_appointments=pending_appointments,
        confirmed_appointments=confirmed_appointments
    )

@app.route("/manager/appointments")
@role_required("manager", "admin")
def manager_appointments():
    appointments = FittingAppointment.query.order_by(
        FittingAppointment.appointment_date.desc()
    ).all()

    # Статистика каталога и заявок
    total_dresses = Dress.query.count()

    total_appointments = FittingAppointment.query.count()

    pending_appointments = FittingAppointment.query.filter_by(
        status="pending"
    ).count()

    confirmed_appointments = FittingAppointment.query.filter_by(
        status="confirmed"
    ).count()

    # Статистика заявок по месяцам
    monthly_rows = (
        db.session.query(
            db.func.date_trunc(
                "month",
                FittingAppointment.created_at
            ).label("month"),
            db.func.count(FittingAppointment.id).label("total")
        )
        .group_by(
            db.func.date_trunc(
                "month",
                FittingAppointment.created_at
            )
        )
        .order_by(
            db.func.date_trunc(
                "month",
                FittingAppointment.created_at
            )
        )
        .all()
    )

    max_monthly_count = max(
        (row.total for row in monthly_rows),
        default=0
    )

    monthly_stats = [
        {
            "month": row.month.strftime("%m.%Y"),
            "total": row.total,
            "width": round(row.total / max_monthly_count * 100)
            if max_monthly_count else 0
        }
        for row in monthly_rows
    ]

    return render_template(
    "manager_appointments.html",
    appointments=appointments,
    total_dresses=total_dresses,
    total_appointments=total_appointments,
    pending_appointments=pending_appointments,
    confirmed_appointments=confirmed_appointments,
    monthly_stats=monthly_stats,
    )

@app.route("/manager/appointments/<int:appointment_id>/confirm", methods=["POST"])
@role_required("manager", "admin")
def confirm_appointment(appointment_id):
    appointment = FittingAppointment.query.get_or_404(appointment_id)

    if appointment.status != "pending":
        flash("Эта заявка уже обработана.")
        return redirect(url_for("manager_appointments"))

    appointment.status = "confirmed"
    db.session.commit()

    log_action(
        "CONFIRM_APPOINTMENT",
        entity_type="fitting_appointment",
        entity_id=appointment.id
    )

    flash("Запись успешно подтверждена.")
    return redirect(url_for("manager_appointments"))


@app.route("/manager/appointments/<int:appointment_id>/cancel", methods=["POST"])
@role_required("manager", "admin")
def cancel_appointment(appointment_id):
    appointment = FittingAppointment.query.get_or_404(appointment_id)

    if appointment.status != "pending":
        flash("Эта заявка уже обработана.")
        return redirect(url_for("manager_appointments"))

    appointment.status = "cancelled"
    db.session.commit()

    log_action(
        "CANCEL_APPOINTMENT",
        entity_type="fitting_appointment",
        entity_id=appointment.id
    )

    flash("Запись отменена.")
    return redirect(url_for("manager_appointments"))

@app.route("/manager/dresses/add", methods=["GET", "POST"])
@role_required("manager", "admin")
def add_dress():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        size = request.form.get("size", "").strip()
        condition_description = request.form.get(
            "condition_description", ""
        ).strip()

        try:
            rental_price = Decimal(request.form.get("rental_price", ""))
            deposit_amount = Decimal(request.form.get("deposit_amount", ""))

            if (
                not rental_price.is_finite()
                or not deposit_amount.is_finite()
                or rental_price < 0
                or deposit_amount < 0
            ):
                raise ValueError

        except (InvalidOperation, ValueError):
            flash("Укажите корректные неотрицательные цены.")
            return render_template("add_dress.html")

        if not name or not size:
            flash("Заполните название платья и размер.")
            return render_template("add_dress.html")

        # Проверяем загруженную фотографию
        uploaded_image = request.files.get("image")
        image_filename = None

        if uploaded_image and uploaded_image.filename:

            if not validate_uploaded_image(uploaded_image):
                flash(
                    "Некорректное изображение. "
                    "Допустимы JPG, JPEG, PNG и WebP размером до 5 МБ."
                )
                return render_template("add_dress.html")

            original_filename = secure_filename(
                uploaded_image.filename
            )
            extension = os.path.splitext(original_filename)[1].lower()

            # Создаём уникальное имя файла
            image_filename = uuid.uuid4().hex + extension

            os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

            upload_path = os.path.join(
                app.config["UPLOAD_FOLDER"],
                image_filename
            )

            uploaded_image.save(upload_path)

        dress = Dress(
            name=name,
            description=description,
            size=size,
            rental_price=rental_price,
            deposit_amount=deposit_amount,
            status="available",
            condition_description=condition_description,
            image_filename=image_filename
        )

        db.session.add(dress)
        db.session.commit()

        log_action(
            "ADD_DRESS",
            entity_type="dress",
            entity_id=dress.id
        )

        flash("Новое платье успешно добавлено!")
        return redirect(url_for("catalog"))

    return render_template("add_dress.html")

@app.route("/manager/dresses/<int:dress_id>/delete", methods=["POST"])
@role_required("manager", "admin")
def delete_dress(dress_id):
    dress = Dress.query.get_or_404(dress_id)

    # Проверяем, есть ли записи на это платье
    appointment = FittingAppointment.query.filter_by(
        dress_id=dress.id
    ).first()

    if appointment:
        flash(
            "Нельзя удалить платье: с ним связана история записей клиентов."
        )
        return redirect(url_for("catalog"))

    # Запоминаем фотографию перед удалением
    image_filename = dress.image_filename

    # Удаляем платье из базы данных
    db.session.delete(dress)
    db.session.commit()

    # Удаляем загруженную фотографию
    if image_filename and os.path.basename(image_filename) == image_filename:
        image_path = os.path.join(
            app.config["UPLOAD_FOLDER"],
            image_filename
        )

        try:
            if os.path.isfile(image_path):
                os.remove(image_path)
        except OSError:
            app.logger.exception("Не удалось удалить фотографию платья")

    log_action(
        "DELETE_DRESS",
        entity_type="dress",
        entity_id=dress_id
    )

    flash("Платье успешно удалено из каталога.")

    return redirect(url_for("catalog"))

@app.route("/manager/dresses/<int:dress_id>/edit", methods=["GET", "POST"])
@role_required("manager", "admin")
def edit_dress(dress_id):
    dress = Dress.query.get_or_404(dress_id)

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        size = request.form.get("size", "").strip()
        condition_description = request.form.get(
            "condition_description", ""
        ).strip()

        status = request.form.get("status", "").strip()

        allowed_statuses = {
            "available",
            "rented",
            "maintenance"
        }

        if status not in allowed_statuses:
            flash("Выбран некорректный статус платья.")
            return render_template("edit_dress.html", dress=dress)

        try:
            rental_price = Decimal(request.form.get("rental_price", ""))
            deposit_amount = Decimal(request.form.get("deposit_amount", ""))

            if (
                not rental_price.is_finite()
                or not deposit_amount.is_finite()
                or rental_price < 0
                or deposit_amount < 0
            ):
                raise ValueError

        except (InvalidOperation, ValueError):
            flash("Укажите корректные неотрицательные цены.")
            return render_template("edit_dress.html", dress=dress)

        if not name or not size:
            flash("Заполните название платья и размер.")
            return render_template("edit_dress.html", dress=dress)

        # Проверяем новую фотографию
        uploaded_image = request.files.get("image")

        if uploaded_image and uploaded_image.filename:

            if not validate_uploaded_image(uploaded_image):
                flash(
                    "Некорректное изображение. "
                    "Допустимы JPG, JPEG, PNG и WebP размером до 5 МБ."
                )
                return render_template("edit_dress.html", dress=dress)

            original_filename = secure_filename(
                uploaded_image.filename
            )
            extension = os.path.splitext(original_filename)[1].lower()

            new_image_filename = uuid.uuid4().hex + extension

            os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

            upload_path = os.path.join(
                app.config["UPLOAD_FOLDER"],
                new_image_filename
            )

            uploaded_image.save(upload_path)

            dress.image_filename = new_image_filename

        # Обновляем информацию о платье
        dress.name = name
        dress.description = description
        dress.size = size
        dress.rental_price = rental_price
        dress.deposit_amount = deposit_amount
        dress.condition_description = condition_description
        dress.status = status

        db.session.commit()

        log_action(
            "EDIT_DRESS",
            entity_type="dress",
            entity_id=dress.id
        )

        flash("Информация о платье успешно обновлена!")
        return redirect(url_for("catalog"))

    return render_template("edit_dress.html", dress=dress)


# Запуск приложения
if __name__ == "__main__":
    app.run(debug=True)
