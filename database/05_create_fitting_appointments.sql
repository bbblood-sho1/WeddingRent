CREATE TABLE fitting_appointments (
    id SERIAL PRIMARY KEY,

    user_id INTEGER NOT NULL
        REFERENCES users(id),

    dress_id INTEGER NOT NULL
        REFERENCES dresses(id),

    appointment_date TIMESTAMP NOT NULL,

    comment TEXT,

    status VARCHAR(30) NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'confirmed', 'cancelled')),

    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_fitting_appointments_user
    ON fitting_appointments(user_id);

CREATE INDEX idx_fitting_appointments_dress
    ON fitting_appointments(dress_id);

CREATE INDEX idx_fitting_appointments_date
    ON fitting_appointments(appointment_date);