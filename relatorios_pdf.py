"""Compõe o relatório de resolução de um chamado em PDF."""

from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import CondPageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


LARANJA = HexColor("#a94f2d")
TEXTO = HexColor("#342d28")
SUAVE = HexColor("#665e57")
LINHA = HexColor("#dedad4")
FUNDO = HexColor("#f5f4f0")
SIMBOLO = Path(__file__).with_name("static") / "img" / "simbolo.png"

TITULO = ParagraphStyle("Título", fontName="Times-Bold", fontSize=32, leading=35,
                        textColor=TEXTO, spaceAfter=12, keepWithNext=True)
ASSUNTO = ParagraphStyle("Assunto", fontName="Helvetica", fontSize=15, leading=20,
                         textColor=TEXTO, spaceAfter=18, keepWithNext=True)
ROTULO = ParagraphStyle("Rótulo", fontName="Helvetica-Bold", fontSize=8.5, leading=12,
                        textColor=LARANJA, spaceAfter=3)
VALOR = ParagraphStyle("Valor", fontName="Helvetica", fontSize=10.5, leading=15, textColor=TEXTO)
SECAO = ParagraphStyle("Seção", fontName="Helvetica-Bold", fontSize=13, leading=17,
                       textColor=LARANJA, spaceBefore=16, spaceAfter=5)
CORPO = ParagraphStyle("Texto", fontName="Helvetica", fontSize=11, leading=16,
                       textColor=TEXTO, spaceAfter=5)


def gerar_relatorio_pdf(chamado_id, relatorio_id, relatorio):
    arquivo = BytesIO()
    referencia = f"Chamado #{chamado_id}  /  Relatório #{relatorio_id}"
    documento = SimpleDocTemplate(
        arquivo, pagesize=A4, title=f"Relatório do chamado #{chamado_id}", author="Call2Help",
        leftMargin=42, rightMargin=42, topMargin=108, bottomMargin=66,
    )

    def decorar_pagina(canvas, doc):
        largura, altura = doc.pagesize
        esquerda = doc.leftMargin + 6
        direita = largura - doc.rightMargin - 6
        canvas.saveState()
        canvas.drawImage(str(SIMBOLO), esquerda, altura - 73, width=31, height=31,
                         preserveAspectRatio=True, anchor="c", mask="auto")
        canvas.setFillColor(TEXTO)
        canvas.setFont("Helvetica-Bold", 15)
        canvas.drawString(esquerda + 39, altura - 61, "Call2Help")
        canvas.setFillColor(SUAVE)
        canvas.setFont("Helvetica", 9)
        canvas.drawRightString(direita, altura - 60, referencia)
        canvas.setStrokeColor(LARANJA)
        canvas.setLineWidth(1.25)
        canvas.line(esquerda, altura - 84, direita, altura - 84)
        canvas.setStrokeColor(LINHA)
        canvas.setLineWidth(0.6)
        canvas.line(esquerda, 52, direita, 52)
        canvas.drawString(esquerda, 35, "Call2Help  /  Atendimento técnico")
        canvas.drawRightString(direita, 35, f"Página {doc.page}")
        canvas.restoreState()

    def campo(rotulo, valor):
        return [Paragraph(rotulo, ROTULO), Paragraph(escape(valor or "Não informado"), VALOR)]

    metadados = Table(
        [
            [campo("Empresa", relatorio["empresa"]), campo("Local de atendimento", relatorio["local_atendimento"])],
            [campo("Técnico responsável", relatorio["tecnico"]),
             campo("Resolução (horário de Brasília)", relatorio["resolvido_em"].strftime("%d/%m/%Y às %H:%M"))],
        ],
        colWidths=[(documento.width - 12) / 2] * 2,
        style=TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), FUNDO),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, LINHA),
            ("BOX", (0, 0), (-1, -1), 0.5, LINHA),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 13),
            ("RIGHTPADDING", (0, 0), (-1, -1), 13),
            ("TOPPADDING", (0, 0), (-1, -1), 10),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ]),
    )
    pagina = [
        Paragraph("Relatório de atendimento", TITULO),
        Paragraph(escape(relatorio["titulo"]), ASSUNTO),
        Paragraph(escape(relatorio["categoria"]), ROTULO),
        metadados,
        Spacer(1, 4),
    ]
    for rotulo, nome in (
        ("Diagnóstico", "diagnostico"),
        ("Serviço realizado", "servico_realizado"),
        ("Conclusão do atendimento", "conclusao_atendimento"),
    ):
        pagina.append(CondPageBreak(74))
        pagina.append(Paragraph(rotulo, SECAO))
        pagina.append(Paragraph("<br/>".join(escape(linha) for linha in relatorio[nome].splitlines()), CORPO))

    documento.build(pagina, onFirstPage=decorar_pagina, onLaterPages=decorar_pagina)
    arquivo.seek(0)
    return arquivo
