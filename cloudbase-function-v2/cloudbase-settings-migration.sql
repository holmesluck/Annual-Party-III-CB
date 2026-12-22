CREATE TABLE IF NOT EXISTS app_settings (
    setting_key   TEXT PRIMARY KEY,
    setting_value TEXT NOT NULL
);

GRANT SELECT, INSERT, UPDATE, DELETE ON app_settings TO service_role;

INSERT INTO app_settings (setting_key, setting_value)
VALUES ('registration_open', 'true')
ON CONFLICT (setting_key) DO NOTHING;
