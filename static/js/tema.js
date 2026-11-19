(() => {
    try {
        if (localStorage.getItem('call2help.tema') === 'escuro') {
            document.documentElement.dataset.theme = 'escuro';
            document.querySelector('meta[name="theme-color"]').content = '#201e1c';
        }
    } catch { /* A página também funciona sem armazenamento local. */ }
})();
