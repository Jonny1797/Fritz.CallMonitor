-- Pro Person "gesehen bis": Verpasste Anrufe bis zu diesem Zeitpunkt zählen nicht als ungesehen.
-- Fügt nur eine Tabelle hinzu (ältere Releases laufen unverändert weiter, kein Rollback nötig).
CREATE TABLE person_seen (
    person_key TEXT PRIMARY KEY,
    seen_until TEXT NOT NULL
);
