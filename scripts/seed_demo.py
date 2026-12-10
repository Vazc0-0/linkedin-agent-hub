"""Fill the hub with realistic example drafts, for demos and screenshots.

Usage: python -m scripts.seed_demo   (uses DATABASE_URL from .env)
"""

from sqlmodel import Session

from app import db
from app.models import Action, ActionKind, ActionStatus, ReferenceNote
from app.services import profile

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


# A fictional profile draft for the /profile editor (no real person).
DEMO_PROFILE = {
    "headline": "Software Engineer em formação | Python · Java · Spring Boot | APIs REST e Azure",
    "about": (
        "Construo automações e integrações que rodam em produção: APIs REST em Python e Java, "
        "funções serverless na Azure e pipelines de dados.\n\n"
        "Hoje estudo Ciência da Computação e trabalho com automação em nuvem. Gosto de pegar "
        "um problema ambíguo, conversar com quem usa e entregar algo que funciona.\n\n"
        "Projetos e código: github.com/seu-usuario. Fale comigo por mensagem."
    ),
    "experience": [
        {
            "title": "Estagiário em Automação e Integrações",
            "company": "Empresa de TI",
            "dates": "abr 2026 - o momento",
            "location": "São Paulo, SP",
            "description": (
                "- Desenvolvi fluxos serverless com Azure Functions e Logic Apps\n"
                "- Integrei APIs REST de monitoramento a relatórios em Power BI\n"
                "- Automatizei pipelines de ETL em Python com Pandas"
            ),
            "confidential": True,
        },
        {
            "title": "Professor de programação",
            "company": "Escola de tecnologia",
            "dates": "ago 2024 - fev 2025",
            "location": "São Paulo, SP",
            "description": "Responsável por aulas de Java e Python.",
            "confidential": False,
        },
    ],
    "education": [
        {
            "school": "Universidade",
            "degree": "Bacharelado em Ciência da Computação",
            "dates": "2025 - 2028",
            "description": "",
        }
    ],
    "skills": [
        {"name": n, "pinned": i < 3}
        for i, n in enumerate(
            [
                "Python",
                "Java",
                "Spring Boot",
                "SQL",
                "APIs REST",
                "Microsoft Azure",
                "Git",
                "PostgreSQL",
                "Pandas",
                "ETL",
            ]
        )
    ],
    "projects": [
        {
            "name": "LinkedIn Agent Hub",
            "stack": "Python, FastAPI, Gemini, SQLModel",
            "link": "https://github.com/Vazc0-0/linkedin-agent-hub",
            "description": "Sistema multiagente com fila de aprovação humana.",
        }
    ],
    "languages": [{"language": "Inglês", "level": "Proficiência profissional"}],
    "custom_url": "seu-nome-dev",
    "open_to_work": {
        "roles": "Software Engineer, Junior Software Engineer",
        "locations": "São Paulo",
        "workplace": "Híbrido ou remoto",
        "start": "Imediato",
        "visibility": "Só recrutadores",
    },
    "photo_banner": {"photo": True, "photo_frame": True, "public": True},
}

DEMO_BENCHMARK = {
    "target": "Software Engineer / Junior Software Engineer candidates aiming at big techs",
    "sections": [
        {
            "section": "headline",
            "patterns": [
                "Cargo-alvo logo no início, mesmo quando ainda é estágio ou formação",
                "2 a 4 tecnologias que aparecem nas vagas, separadas por | ou ·",
                "Um domínio ou tipo de problema (APIs, dados, cloud) em vez de adjetivos",
            ],
            "illustrative_example": "Software Engineer | Python · Java | APIs REST e Azure",
        },
        {
            "section": "experience",
            "patterns": [
                "Bullets que começam com verbo de ação no passado",
                "Tecnologia citada no contexto em que foi usada",
                "Impacto descrito mesmo sem números, quando eles são confidenciais",
            ],
            "illustrative_example": "- Automatizei a coleta de custos de nuvem via APIs REST",
        },
    ],
}


def main() -> None:
    db.init_db()
    with Session(db.engine) as session:
        session.add_all(DEMO)
        for section, data in DEMO_PROFILE.items():
            profile.save(session, section, data)
        profile.put_value(session, profile.BENCHMARK_KEY, DEMO_BENCHMARK)
        session.add(
            ReferenceNote(
                label="Exemplo: SWE backend em banco",
                summary="Título direto com stack e domínio; experiências contadas por impacto.",
                patterns=[
                    {
                        "section": "headline",
                        "pattern": "Cargo, stack principal e domínio de negócio no título.",
                        "how_to_apply": "Troque o foco secundário pelo domínio que você quer.",
                    }
                ],
                keywords=["Java", "Spring Boot", "APIs REST"],
                avoid=["Listar ferramentas sem contexto"],
            )
        )
        session.commit()
    print(f"Seeded {len(DEMO)} demo actions, a demo profile and a benchmark.")


if __name__ == "__main__":
    main()
