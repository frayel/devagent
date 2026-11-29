document.addEventListener('DOMContentLoaded', () => {
    // Barras proporcionais nas tabelas
    document.querySelectorAll('tbody[data-rank]').forEach(tb => {
        const is = [...tb.querySelectorAll('i[data-v]')];
        if (!is.length) return;
        const max = Math.max(...is.map(i => parseFloat(i.dataset.v)));
        if (max === 0) return;
        is.forEach(i => i.style.width = (18 + 70 * (parseFloat(i.dataset.v) / max)) + '%');
    });

    prepararHeatmaps(document);

    // Heatmap como treemap: a área de cada tile é proporcional ao peso (fração
    // do volume financeiro entre os dez maiores). Sem este trecho, vale o
    // layout em linhas da spec 169, que não respeita a proporção.
    // Consulta a cada vez: o seletor da Maré (spec 174b) troca o heatmap do card.
    const redesenhar = () => document.querySelectorAll('.heatmap').forEach(desenharTreemap);
    redesenhar();
    let larguraAnterior = window.innerWidth;
    window.addEventListener('resize', () => {
        if (window.innerWidth === larguraAnterior) return;
        larguraAnterior = window.innerWidth;
        redesenhar();
    });
    // A fonte pode chegar depois: com ela o rótulo muda de largura.
    window.addEventListener('load', redesenhar);

    // Seletor de pregão (issue 883): a CSP bloqueia `onchange` inline, então a troca
    // de data envia o formulário daqui. Vale em toda página que usa o base.html.
    document.querySelectorAll('select.seletor-data').forEach(sel => {
        sel.addEventListener('change', () => { if (sel.form) sel.form.submit(); });
    });

    // A aba aberta fica na URL (?aba=) e segue junto na troca de data e no
    // "Voltar para hoje", para a recarga não voltar à Visão Geral (issue 883).
    const lembrarAba = (categoria) => {
        const url = new URL(window.location.href);
        url.searchParams.set('aba', categoria);
        try { history.replaceState(history.state, '', url); } catch (e) { /* URL fica como está */ }
        document.querySelectorAll('form input[type="hidden"][name="aba"]').forEach(campo => {
            campo.value = categoria;
            campo.disabled = false;
        });
        document.querySelectorAll('a.voltar-hoje').forEach(link => {
            const destino = new URL(link.getAttribute('href'), window.location.href);
            destino.searchParams.set('aba', categoria);
            link.setAttribute('href', destino.pathname + destino.search);
        });
    };

    // Abas de Navegação Contextual
    const abas = document.querySelectorAll('.aba-btn');
    const todosPaineis = document.querySelectorAll('.painel');

    // Spec 203: em Só Sinais o card "Em vários radares" sobe para antes do
    // Ibovespa. Move o nó (não a propriedade CSS `order`) para o foco do teclado
    // e o leitor de tela seguirem a ordem desenhada; um comentário guarda o lugar
    // de origem, e as outras abas o devolvem para lá.
    const confluencia = document.querySelector('section.painel-confluencia');
    const ibovespa = document.querySelector('section.painel-ibovespa');
    const origemConfluencia = (confluencia && ibovespa) ? document.createComment('confluencia') : null;
    if (origemConfluencia) confluencia.before(origemConfluencia);
    const posicionarConfluencia = (emSinais) => {
        if (!origemConfluencia) return;
        if (emSinais) ibovespa.before(confluencia);
        else origemConfluencia.after(confluencia);
    };

    abas.forEach(aba => {
        aba.addEventListener('click', () => {
            const categoria = aba.getAttribute('data-aba');

            abas.forEach(a => a.classList.remove('ativo'));
            aba.classList.add('ativo');
            if (categoria) lembrarAba(categoria);

            document.body.classList.remove('modo-so-sinais');
            posicionarConfluencia(categoria === 'sinais');

            if (categoria === 'sinais') {
                document.body.classList.add('modo-so-sinais');
                todosPaineis.forEach(p => p.style.display = '');
            } else {
                todosPaineis.forEach(p => {
                    if (p.classList.contains(categoria)) {
                        p.style.display = '';
                    } else {
                        if(p.classList.contains('visao-geral') || p.classList.contains('sentimento-risco') || p.classList.contains('rankings') || p.classList.contains('alertas')) {
                            p.style.display = 'none';
                        }
                    }
                });
            }
        });
    });

    todosPaineis.forEach(p => {
        if (!p.classList.contains('visao-geral') && (p.classList.contains('sentimento-risco') || p.classList.contains('rankings') || p.classList.contains('alertas'))) {
            p.style.display = 'none';
        }
    });

    // Spec 156: /?aba=<data-aba> abre essa aba, como um clique no botão. Valor
    // ausente ou que não corresponde a nenhuma aba mantém a Visão Geral.
    const abaPedida = new URLSearchParams(window.location.search).get('aba');
    if (abaPedida) {
        const botao = [...abas].find(a => a.getAttribute('data-aba') === abaPedida);
        if (botao) botao.click();
    }

    // Densidade Dinamica
    const btnDensidade = document.getElementById('btn-densidade');
    if (btnDensidade) {
        const grade = document.querySelector('.grade');

        // Spec 146: com o armazenamento bloqueado (cookies desligados, modo
        // restrito), ler localStorage lança e derrubava o resto deste handler.
        const lerDensidade = () => { try { return localStorage.getItem('densidade'); } catch (e) { return null; } };
        const gravarDensidade = (v) => { try { localStorage.setItem('densidade', v); } catch (e) { /* sem memória da escolha */ } };
        const densidadeState = lerDensidade();
        if (densidadeState === 'compacto') {
            grade.classList.add('compacto');
            btnDensidade.textContent = 'Confortável';
            btnDensidade.classList.add('ativo');
        }

        btnDensidade.addEventListener('click', () => {
            if (grade.classList.contains('compacto')) {
                grade.classList.remove('compacto');
                btnDensidade.textContent = 'Compacto';
                btnDensidade.classList.remove('ativo');
                gravarDensidade('confortavel');
            } else {
                grade.classList.add('compacto');
                btnDensidade.textContent = 'Confortável';
                btnDensidade.classList.add('ativo');
                gravarDensidade('compacto');
            }
        });
    }

});

document.addEventListener("DOMContentLoaded", () => {
    // Grafico Ibovespa
    const graficoIbovespa = document.getElementById('grafico-ibovespa');
    if (graficoIbovespa) {
        var dates = JSON.parse(graficoIbovespa.getAttribute('data-dates'));
        var closes = JSON.parse(graficoIbovespa.getAttribute('data-closes'));
        var tooltips = JSON.parse(graficoIbovespa.getAttribute('data-tooltips') || '[]');
        // Spec 145: a cor segue o sinal do período (último contra primeiro ponto),
        // não o do dia, que continua no card (DESIGN.md, seção 5).
        var periodo_positivo = graficoIbovespa.getAttribute('data-periodo-positivo') === 'true';

        // O Plotly não entende var(--x): resolve os tokens do tema para cores reais.
        var css = function(n) { return getComputedStyle(document.documentElement).getPropertyValue(n).trim(); };
        var cor = css(periodo_positivo ? '--alta' : '--baixa');
        var validos = closes.filter(function(c) { return c !== null && isFinite(c); });
        var minimo = Math.min.apply(null, validos);
        var maximo = Math.max.apply(null, validos);

        // Base invisível no mínimo do período: o preenchimento vai até ela, não até zero.
        var base = {
            x: dates,
            y: dates.map(function() { return minimo; }),
            type: 'scatter',
            mode: 'lines',
            line: { width: 0 },
            hoverinfo: 'skip',
            showlegend: false
        };
        var trace = {
            x: dates,
            y: closes,
            type: 'scatter',
            mode: 'lines',
            line: { color: cor, width: 1.5 },
            fill: 'tonexty',
            fillcolor: css(periodo_positivo ? '--alta-area' : '--baixa-area'),
            text: tooltips,
            // O texto de cada ponto vem pronto do servidor; o último traz o
            // fechamento anterior e a variação do dia (spec 145).
            hovertemplate: '%{text}<extra></extra>'
        };

        if (typeof Painel !== 'undefined' && Painel.grafico) {
            Painel.grafico('grafico-ibovespa', [base, trace], {
                margin: { t: 16, r: 64, b: 24, l: 8 },
                // Eixo Y nunca começa em zero: 2% abaixo do mínimo do período.
                yaxis: {
                    showgrid: true,
                    gridcolor: css('--borda'),
                    zeroline: false,
                    side: 'right',
                    range: [minimo * 0.98, maximo + (maximo - minimo) * 0.05]
                }
            });
        }
    }
});

// Treemap "squarified" (Bruls, Huizing e van Wijk, 2000): reparte o retângulo
// largura x altura em retângulos de área proporcional a cada valor, perto de
// quadrados. Devolve {x, y, w, h} na ordem dos valores recebidos.
function treemap(valores, largura, altura) {
    const total = valores.reduce((a, b) => a + b, 0);
    const rects = new Array(valores.length);
    if (!(total > 0)) return rects.fill({ x: 0, y: 0, w: 0, h: 0 });
    const itens = valores
        .map((v, i) => ({ i, a: (v / total) * largura * altura }))
        .sort((p, q) => q.a - p.a);
    let x = 0, y = 0, w = largura, h = altura;
    const soma = l => l.reduce((a, t) => a + t.a, 0);
    const pior = (l, lado) => {
        const s = soma(l);
        const maior = Math.max(...l.map(t => t.a));
        const menor = Math.min(...l.map(t => t.a));
        return Math.max((lado * lado * maior) / (s * s), (s * s) / (lado * lado * menor));
    };
    const assentar = l => {
        const s = soma(l);
        if (w >= h) {
            const lw = s / h;
            let yy = y;
            l.forEach(t => { const th = t.a / lw; rects[t.i] = { x, y: yy, w: lw, h: th }; yy += th; });
            x += lw; w -= lw;
        } else {
            const lh = s / w;
            let xx = x;
            l.forEach(t => { const tw = t.a / lh; rects[t.i] = { x: xx, y, w: tw, h: lh }; xx += tw; });
            y += lh; h -= lh;
        }
    };
    let linha = [];
    for (const t of itens) {
        const lado = Math.min(w, h);
        if (!linha.length || pior(linha.concat([t]), lado) <= pior(linha, lado)) {
            linha.push(t);
        } else {
            assentar(linha);
            linha = [t];
        }
    }
    if (linha.length) assentar(linha);
    return rects;
}

// Posiciona os tiles de um .heatmap. A altura começa em 35% da largura, entre
// 120 e 180 px, e cresce até o rótulo de todo tile caber, no máximo 3 vezes.
function desenharTreemap(heatmap) {
    const tiles = [...heatmap.querySelectorAll('.heatmap-ativo')];
    const pesos = tiles.map(el => Math.max(parseFloat(el.dataset.peso) || 0, 0));
    if (!tiles.length || !(pesos.reduce((a, b) => a + b, 0) > 0)) return;
    heatmap.classList.add('treemap');
    const largura = heatmap.clientWidth;
    if (!largura) return;
    const base = Math.min(180, Math.max(120, Math.round(largura * 0.35)));
    const VAO = 1; // metade do espaço entre dois tiles
    const cabe = el => el.scrollWidth <= el.clientWidth && el.scrollHeight <= el.clientHeight;
    let altura = base;
    for (;;) {
        heatmap.style.height = altura + 'px';
        treemap(pesos, largura, altura).forEach((r, i) => {
            const el = tiles[i];
            el.style.setProperty('--tm-x', (r.x + VAO) + 'px');
            el.style.setProperty('--tm-y', (r.y + VAO) + 'px');
            el.style.setProperty('--tm-w', Math.max(r.w - 2 * VAO, 0) + 'px');
            el.style.setProperty('--tm-h', Math.max(r.h - 2 * VAO, 0) + 'px');
        });
        if (tiles.every(cabe) || altura >= base * 3) break;
        altura = Math.min(Math.round(altura * 1.15), base * 3);
    }
}

// Variáveis de cor e peso dos tiles do heatmap: a CSP proíbe style inline.
function prepararHeatmaps(raiz) {
    raiz.querySelectorAll('.heatmap-ativo').forEach(el => {
        const peso = parseFloat(el.dataset.peso);
        el.style.setProperty('--ativo-peso', peso);
        el.style.setProperty('--ativo-cor', el.dataset.cor);
        el.style.setProperty('--ativo-opacidade', el.dataset.opacidade);
    });
}

// Seletor Marolas, Ondas e Maré (spec 174b). Sem JavaScript, cada opção é um
// link que recarrega a página com ?nivel=. Com ele, o clique busca só o card
// em /mare/card, troca o .mare-corpo e põe o nível na URL. Os links do
// fragmento são refeitos sobre a URL da página, para `data` e `aba` seguirem.
function linksDoNivel(seletor) {
    seletor.querySelectorAll('a[data-nivel]').forEach(link => {
        const destino = new URL(window.location.href);
        destino.searchParams.set('nivel', link.dataset.nivel);
        link.setAttribute('href', destino.search);
    });
}

// Carga do card (spec 182): o clique responde no mesmo quadro (destaque,
// aria-busy e o anel de carga em .carregando); o card só esmaece se a
// resposta passar de MARE_ESMAECER_MS; acima de MARE_DESISTIR_MS, ou com
// erro, a página recarrega pelo href, como na 174b. Um clique em outra opção
// aborta o pedido em curso; um clique na que já carrega é ignorado. A região
// viva .mare-anuncio fica fora do .mare-corpo e só troca de texto.
const MARE_ESMAECER_MS = 150;
const MARE_DESISTIR_MS = 8000;
let mareCarga = null;

function encerrarCargaMare(carga) {
    clearTimeout(carga.esmaecer);
    clearTimeout(carga.desistir);
}

document.addEventListener('click', evento => {
    if (evento.defaultPrevented || evento.button !== 0 || evento.metaKey || evento.ctrlKey || evento.shiftKey || evento.altKey) return;
    const link = evento.target.closest && evento.target.closest('.mare-nivel a[data-nivel]');
    if (!link || typeof fetch !== 'function') return;
    const corpo = link.closest('.mare-corpo');
    if (!corpo) return;
    evento.preventDefault();
    const nivel = link.dataset.nivel;
    if (mareCarga && mareCarga.corpo === corpo && mareCarga.nivel === nivel) return;
    if (mareCarga) {
        encerrarCargaMare(mareCarga);
        mareCarga.controle.abort();
    }
    corpo.querySelectorAll('.mare-nivel a[data-nivel]').forEach(opcao => {
        opcao.removeAttribute('aria-current');
        opcao.removeAttribute('aria-busy');
        opcao.classList.remove('carregando');
    });
    link.setAttribute('aria-current', 'true');
    link.setAttribute('aria-busy', 'true');
    link.classList.add('carregando');
    corpo.setAttribute('aria-busy', 'true');
    const rotulo = (link.firstChild && link.firstChild.textContent || nivel).trim();
    const regiao = corpo.parentElement && corpo.parentElement.querySelector('.mare-anuncio');
    if (regiao) regiao.textContent = 'Carregando ' + rotulo;

    const controle = typeof AbortController === 'function' ? new AbortController() : { abort() {}, signal: undefined };
    const carga = { corpo, nivel, controle, desistiu: false };
    carga.esmaecer = setTimeout(() => corpo.classList.add('atualizando'), MARE_ESMAECER_MS);
    carga.desistir = setTimeout(() => { carga.desistiu = true; controle.abort(); }, MARE_DESISTIR_MS);
    mareCarga = carga;

    const pagina = new URL(window.location.href);
    const pedido = new URLSearchParams({ nivel });
    const data = pagina.searchParams.get('data');
    if (data) pedido.set('data', data);
    fetch('/mare/card?' + pedido.toString(), { headers: { 'Accept': 'text/html' }, signal: controle.signal })
        .then(r => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.text(); })
        .then(html => {
            if (mareCarga !== carga) return;
            const modelo = document.createElement('template');
            modelo.innerHTML = html;
            const novo = modelo.content.querySelector('.mare-corpo');
            if (!novo) throw new Error('fragmento sem .mare-corpo');
            encerrarCargaMare(carga);
            mareCarga = null;
            corpo.replaceWith(novo);
            if (regiao) regiao.textContent = novo.dataset.anuncio || '';
            pagina.searchParams.set('nivel', nivel);
            try { history.replaceState(history.state, '', pagina); } catch (e) { /* URL fica como está */ }
            novo.querySelectorAll('.mare-nivel').forEach(linksDoNivel);
            prepararHeatmaps(novo);
            novo.querySelectorAll('.heatmap').forEach(desenharTreemap);
        })
        .catch(() => {
            // Pedido trocado por um clique mais novo: quem desenha é o outro.
            if (mareCarga !== carga && !carga.desistiu) return;
            encerrarCargaMare(carga);
            window.location.href = link.href;
        });
});
