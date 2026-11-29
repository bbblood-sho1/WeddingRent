from db import db


class FittingAppointment(db.Model):
    __tablename__ = "fitting_appointments"

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False
    )

    dress_id = db.Column(
        db.Integer,
        db.ForeignKey("dresses.id"),
        nullable=False
    )
    user = db.relationship(
    "User",
    backref="fitting_appointments"
    )

    dress = db.relationship(
    "Dress",
    backref="fitting_appointments"
    )

    appointment_date = db.Column(
        db.DateTime,
        nullable=False
    )

    comment = db.Column(db.Text)

    status = db.Column(
        db.String(30),
        nullable=False,
        default="pending"
    )

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        server_default=db.func.current_timestamp()
    )
