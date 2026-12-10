"""Fill the hub with realistic example drafts, for demos and screenshots.

Usage: python -m scripts.seed_demo   (uses DATABASE_URL from .env)
"""

from sqlmodel import Session

from app import db
from app.models import Action, ActionKind, ActionStatus

DEMO = [
    Action(
        kind=ActionKind.PROFILE_AUDIT,
        agent="profile_auditor",
        title="Auditoria do perfil: 58/100",
        target="perfil completo",
        content=(
            "O perfil mostra boa base técnica, mas não deixa claro o foco em SWE/FDE e quase "
            "não traz resultados mensuráveis. Recrutadores de big techs e bancos dificilmente "
            "o encontrariam pelas palavras-chave atuais.\n\n"
            "Mudanças recomendadas:\n"
            '1. [P1 · headline] Trocar "Desenvolvedor | Apaixonado por tecnologia" por cargo + '
            "especialidade + stack.\n   Por quê: o headline é o campo de maior peso na busca de "
            "recrutadores.\n"
            "2. [P1 · experience] Reescrever as experiências com bullets de impacto (verbo + o "
            "que fez + resultado).\n   Por quê: listas de tarefas não mostram ownership.\n"
            "3. [P2 · about] Abrir o Sobre com uma frase de posicionamento e fechar com CTA.\n"
            '   Por quê: só as 3 primeiras linhas aparecem sem clicar em "ver mais".\n'
            "4. [P2 · featured] Fixar 2 projetos do GitHub na seção Em destaque.\n"
            "   Por quê: prova de trabalho pesa muito para FDE.\n"
            "5. [P3 · skills] Fixar Python, APIs REST e Cloud como top 3.\n"
            "   Por quê: são os filtros mais usados em vagas de banco."
        ),
        rationale=(
            "4/10  Headline\n      Genérico, sem cargo-alvo nem palavras-chave.\n"
            "6/10  Sobre\n      Boa história, mas sem gancho nem CTA.\n"
            "4/10  Experiência\n      Lista de tarefas, nenhuma métrica.\n"
            "7/10  Competências\n      Boas, mas fora de ordem de relevância.\n"
            "5/10  Prova de trabalho\n      Projetos existem, mas não estão em destaque.\n"
            "7/10  Consistência\n      Narrativa coerente entre as seções.\n"
            "5/10  Busca de recrutadores\n      Faltam termos como FDE, cloud e APIs."
        ),
    ),
    Action(
        kind=ActionKind.PROFILE_UPDATE,
        agent="profile_optimizer",
        title="Atualizar headline",
        target="headline",
        context="Desenvolvedor | Apaixonado por tecnologia",
        content="Software Engineer | Forward Deployed Engineer | Python · APIs · Cloud · IA "
        "aplicada | Transformo problemas de negócio em software em produção",
        rationale="- Cargo-alvo explícito no início\n- Stack pesquisável por recrutadores\n"
        "Palavras-chave: Software Engineer, FDE, Python, Cloud",
    ),
    Action(
        kind=ActionKind.POST,
        agent="post_writer",
        title="Projeto: agente de IA para o LinkedIn",
        content=(
            "Deixei uma IA cuidar do meu LinkedIn. Mas com uma regra: nada sai sem eu aprovar.\n\n"
            "O problema: manter o perfil atualizado e postar com frequência toma um tempo que "
            "eu prefiro gastar construindo.\n\n"
            "O que construí: um sistema com agentes que escrevem rascunhos de posts, auditam o "
            "perfil e sugerem respostas. Tudo cai numa fila de aprovação, onde eu edito, aprovo "
            "ou rejeito. Os posts aprovados saem pela API oficial do LinkedIn.\n\n"
            "Decisões que mais me ensinaram:\n"
            "→ Saída estruturada em vez de texto livre, validada com Pydantic\n"
            "→ Uma máquina de estados como único caminho até a publicação\n"
            "→ Respeitar os limites da API em vez de automatizar o navegador\n\n"
            "Você deixaria um agente postar por você?\n\n"
            "https://github.com/Vazc0-0/linkedin-agent-hub\n\n"
            "#Python #IA #FastAPI #SoftwareEngineering"
        ),
        rationale="Mostra ownership de ponta a ponta e julgamento técnico, que é o que "
        "recrutadores de FDE procuram.",
        context="[project] LinkedIn Agent Hub",
    ),
    Action(
        kind=ActionKind.COMMENT,
        agent="engagement",
        title="Comentar post de Ana Souza",
        target="https://www.linkedin.com/feed/",
        content="Concordo que o gargalo raramente é o modelo. No meu último projeto o que mais "
        "mudou o resultado foi validar a saída com schema antes de qualquer ação. Vocês usam "
        "avaliação automática antes de colocar em produção?",
        rationale="Traz uma experiência concreta e termina com pergunta, o que abre conversa.",
        context="Post sobre levar agentes de IA para produção",
    ),
    Action(
        kind=ActionKind.DM_REPLY,
        agent="engagement",
        title="Responder Recrutadora (banco)",
        target="Recrutadora",
        content="Olá! Obrigado pelo contato, a vaga me interessa bastante, principalmente pela "
        "parte de trabalhar perto dos times de negócio. Posso te mandar meu currículo "
        "atualizado e combinamos um horário para conversar?",
        rationale="Mostra interesse e propõe o próximo passo sem se comprometer com datas.",
        context="Oi Gabriel, vi seu perfil e tenho uma vaga de engenheiro de software...",
    ),
    Action(
        kind=ActionKind.POST,
        agent="post_writer",
        status=ActionStatus.DONE,
        title="Estudo: certificação em cloud",
        external_id="urn:li:share:7400000000000000000",
        content="Mais um passo nos estudos de cloud...",
    ),
]


def main() -> None:
    db.init_db()
    with Session(db.engine) as session:
        session.add_all(DEMO)
        session.commit()
    print(f"Seeded {len(DEMO)} demo actions.")


if __name__ == "__main__":
    main()
