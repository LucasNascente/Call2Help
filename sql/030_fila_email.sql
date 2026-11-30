CREATE TABLE fila_email (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    destinatario text NOT NULL,
    assunto text NOT NULL,
    corpo text,
    criado_em timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    enviar_apos timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expira_em timestamptz,
    tentativas integer NOT NULL DEFAULT 0,
    reservado_ate timestamptz,
    reserva uuid,
    enviado_em timestamptz,
    descartado_em timestamptz,
    ultimo_erro text
);
CREATE INDEX fila_email_disponiveis ON fila_email(enviar_apos, id)
    WHERE enviado_em IS NULL AND descartado_em IS NULL;
