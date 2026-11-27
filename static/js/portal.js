(() => {
    'use strict';
    const find = (selector, scope = document) => scope.querySelector(selector);
    const all = (selector, scope = document) => [...scope.querySelectorAll(selector)];

    function showTheme(theme) {
        document.documentElement.dataset.theme = theme;
        find('meta[name="theme-color"]').content = theme === 'escuro' ? '#201e1c' : '#fcfcfa';
        all('[data-tema]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.tema === theme)));
    }
    showTheme(document.documentElement.dataset.theme);
    all('[data-tema-controles]').forEach(group => { group.hidden = false; });
    all('[data-tema]').forEach(button => button.addEventListener('click', () => {
        showTheme(button.dataset.tema);
        try { localStorage.setItem('call2help.tema', button.dataset.tema); } catch { /* Tema só nesta página. */ }
    }));
    window.addEventListener('storage', event => {
        if (event.key === 'call2help.tema') showTheme(event.newValue === 'escuro' ? 'escuro' : 'claro');
    });
    all('[data-senha]').forEach(button => {
        button.hidden = false;
        const field = document.getElementById(button.dataset.senha);
        const label = button.getAttribute('aria-label').replace(/^Mostrar /, '');
        button.addEventListener('click', () => {
            const show = field.type === 'password';
            field.type = show ? 'text' : 'password';
            button.setAttribute('aria-label', (show ? 'Ocultar ' : 'Mostrar ') + label);
            button.setAttribute('aria-pressed', String(show));
        });
    });

    // A busca trabalha apenas com as linhas que o Flask ou a prévia já exibiram.
    const filters = find('[data-filtros-locais]');
    if (filters) {
        filters.hidden = false;
        filters.classList.add('enhanced');
        const rows = all('[data-linha]');
        const search = find('#q', filters);
        const status = find('select[data-status]', filters);
        const priority = find('select[data-prioridade]', filters);
        const toggle = find('[data-alternar-filtros]', filters);
        toggle?.addEventListener('click', () => {
            const opened = filters.classList.toggle('aberto-filtros');
            toggle.setAttribute('aria-expanded', String(opened));
            toggle.setAttribute('aria-label', opened ? 'Ocultar filtros' : 'Mostrar filtros');
        });
        function filterRows() {
            const term = search.value.trim().toLocaleLowerCase('pt-BR');
            let count = 0;
            for (const row of rows) {
                const match = row.dataset.assunto.toLocaleLowerCase('pt-BR').includes(term)
                    || row.dataset.numero === term.replace(/^#/,'');
                row.hidden = !match || Boolean(status?.value && row.dataset.status !== status.value)
                    || Boolean(priority?.value && row.dataset.prioridade !== priority.value);
                if (!row.hidden) count++;
            }
            const summary = find('[data-total]');
            if (!summary) return;
            summary.textContent = count + (count === 1 ? ' chamado' : ' chamados');
            summary.hidden = !count;
            find('.tabela-chamados').hidden = !count;
            find('[data-busca-vazia]').hidden = Boolean(count);
        }
        filters.addEventListener('input', filterRows);
        filters.addEventListener('change', filterRows);
        find('[data-limpar]')?.addEventListener('click', () => {
            search.value = '';
            if (status) status.value = '';
            if (priority) priority.value = '';
            filterRows();
            search.focus();
        });
        rows.forEach(row => row.addEventListener('click', event => {
            if (event.target.closest('a') || window.getSelection()?.toString()) return;
            find('a', row).click();
        }));
    }

    // A prévia de anexos existe apenas na memória desta página de exemplo.
    const drop = find('[data-exemplo-arquivos]');
    if (drop) {
        const picker = find('input', drop);
        const list = find('[data-selecionados]');
        const previewFiles = files => {
            for (const file of files) {
                const row = document.createElement('li');
                let url;
                if (['image/jpeg','image/png','image/webp'].includes(file.type)) {
                    const image = document.createElement('img');
                    image.alt = '';
                    url = URL.createObjectURL(file);
                    image.src = url;
                    row.append(image);
                }
                const details = document.createElement('span');
                const name = document.createElement('strong');
                name.textContent = file.name;
                const size = document.createElement('small');
                size.textContent = Math.ceil(file.size / 1024).toLocaleString('pt-BR') + ' KB';
                details.append(name, size);
                const remove = document.createElement('button');
                remove.type = 'button';
                remove.className = 'icone-btn';
                remove.setAttribute('aria-label', 'Remover ' + file.name);
                remove.textContent = '×';
                remove.addEventListener('click', () => {
                    if (url) URL.revokeObjectURL(url);
                    row.remove();
                    picker.focus();
                });
                row.append(details, remove);
                list.append(row);
            }
        };
        picker.addEventListener('change', () => { previewFiles(picker.files); picker.value = ''; });
        drop.addEventListener('dragover', event => { event.preventDefault(); drop.classList.add('arrastando'); });
        drop.addEventListener('dragleave', () => drop.classList.remove('arrastando'));
        drop.addEventListener('drop', event => {
            event.preventDefault();
            drop.classList.remove('arrastando');
            previewFiles(event.dataTransfer.files);
        });
    }

    // O navegador continua enviando os formulários diretamente às rotas originais.
    all('form[data-validar]').forEach(form => {
        const controls = all('input:not([type=hidden]), textarea, select', form);
        function errorFor(field, message) {
            const note = document.getElementById('erro-' + field.id);
            if (!note) return;
            note.textContent = message;
            note.hidden = !message;
            if (message) field.setAttribute('aria-invalid','true');
            else field.removeAttribute('aria-invalid');
        }
        controls.forEach(field => {
            field.addEventListener('invalid', () => {
                let message = field.validationMessage;
                if (field.validity.valueMissing) message = field.tagName === 'SELECT' ? 'Selecione uma opção.' : 'Preencha este campo.';
                if (field.validity.typeMismatch) message = 'Informe um e-mail válido.';
                errorFor(field, message);
            });
            field.addEventListener('input', () => errorFor(field, ''));
        });
        if (form.hasAttribute('data-form-atribuicao')) {
            const motivo = form.elements.motivo_escalonamento;
            form.addEventListener('submit', event => {
                if (event.submitter?.value !== 'escalonar' || motivo.value.trim()) return;
                event.preventDefault();
                errorFor(motivo, 'Informe por que o chamado precisa de um nível superior.');
                motivo.focus();
            });
        }
        if (form.hasAttribute('data-form-chamado')) {
            const button = find('button[type=submit]', form);
            form.addEventListener('submit', () => { button.disabled = true; button.textContent = 'Enviando…'; });
            window.addEventListener('pageshow', () => { button.disabled = false; button.textContent = 'Enviar chamado'; });
        }
    });
})();
