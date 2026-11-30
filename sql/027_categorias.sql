ALTER TABLE chamados ADD COLUMN categoria text NOT NULL DEFAULT 'Outros'
    CHECK (categoria IN ('Hardware', 'Rede', 'Software', 'Impressora', 'Outros'));

ALTER TABLE usuarios ADD COLUMN categorias_tecnicas text[] NOT NULL DEFAULT '{}'
    CHECK (categorias_tecnicas <@ ARRAY['Hardware', 'Rede', 'Software', 'Impressora', 'Outros']::text[]);
