from db import db


class Dress(db.Model):
    __tablename__ = "dresses"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text)
    size = db.Column(db.String(20), nullable=False)
    image_filename = db.Column(db.String(255), nullable=True)
    rental_price = db.Column(
        db.Numeric(10, 2),
        nullable=False
    )

    deposit_amount = db.Column(
        db.Numeric(10, 2),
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