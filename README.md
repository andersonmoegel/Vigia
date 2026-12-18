# Vigia 4.3

Monitor de sistema, diagnóstico, segurança e limpeza inteligente para **Windows**, desenvolvido em Python com interface gráfica em Tkinter/ttk.

![Tela inicial do Vigia](docs/screenshots/visao-geral.png)

## Funcionalidades

### Painel
- **Visão geral:** índice de saúde do computador (0–100), uso de CPU, RAM e disco em tempo real, gráfico de tráfego de rede (download/upload), botão de teste de velocidade, status de proteção e atalhos para próximas ações.
- **Diagnóstico:** análise completa de desempenho, discos, inicialização, rede, segurança e aplicativos sem alterar arquivos ou configurações (com verificação opcional `sfc /verifyonly` em modo administrador).
- **Sugestões:** recomendações condicionais com contexto antes de encerrar aplicativos ou serviços.
- **Notificações:** alertas de uso atípico (baseados em médias locais após 20 amostras), desconexões, inicialização e mudanças de segurança.

### Computador
- **Desempenho:** médias de CPU e memória em blocos de 15 minutos nas últimas 24 horas.
- **Processos:** listagem de programas em execução com uso de CPU/RAM e identificação da organização publicadora.
- **Usuários:** sessões ativas, conectadas e desconectadas do Windows.
- **Serviços:** consulta de serviços em segundo plano com detalhes e empresa responsável.
- **Inicialização:** pausa e restauração segura de entradas `Run` da conta atual.
- **Meu computador:** informações de componentes, capacidade e sensores.

### Aplicativos
- **Instalados:** consulta de programas instalados, favoritos e desinstalação.
- **Explorar:** busca de aplicativos no catálogo do **WinGet**.
- **Atualizações:** listagem de versões disponíveis e agendamento diário de verificação (`HH:MM`).

### Segurança
- **Central de segurança:** pontuação própria baseada apenas em critérios efetivamente verificados.
- **Firewall:** status dos perfis Domínio, Privado e Público.
- **Ameaças:** consulta de detecções do Microsoft Defender.
- **Assinaturas:** verificação da assinatura digital dos arquivos.

### Rede
- **Dispositivos:** vizinhos encontrados no cache ARP.
- **Conexões:** conexões TCP ativas e respectivos processos.
- **Portas:** portas TCP/UDP em escuta.
- **Arquivos (SMB):** sessões de compartilhamento de arquivos.
- **Consumo:** tráfego recebido e enviado por aplicativo.
- **Estabilidade:** latência e perda de pacotes (ping opcional para `1.1.1.1` mediante autorização).

### Manutenção
- **Limpeza inteligente:**
  - Temporários do usuário, Temp do Windows, relatórios de falhas, caches gráficos e caches de Chrome, Edge, Brave e Firefox (sem tocar em senhas, cookies ou histórico);
  - Idade mínima configurável (`1`, `7`, `15` ou `30` dias);
  - Análise separada de arquivos pessoais grandes (100 MiB+), antigos (180+ dias) ou duplicados;
  - Revisão antes da exclusão e acesso direto à Lixeira do Windows.
- **Armazenamento:** visão geral de espaço ocupado e livre.
- **Eventos:** registro local das atividades (até ~500 eventos e ~90 dias de histórico em SQLite).
- **Relatórios:** exportação de relatórios em **PDF** e **CSV**.

### Experiência e atalhos
- Modos **Essencial** (simplificado) e **Profissional** (colunas técnicas completas).
- Tema **Escuro** e modo **Compacto** / **Bandeja do sistema**.
- `Ctrl + K`: busca rápida de telas e tarefas.
- `Ctrl + F`: filtro da tabela atual ou busca geral.
- `Alt + ←`: voltar à tela anterior.
- `F5`: atualizar dados.

## Estrutura do projeto

```text
.
├── Vigia.pyw                    # Código-fonte principal (Python / Tkinter)
├── Vigia.ico                    # Ícone da aplicação
├── Guia-Vigia.txt               # Guia de uso completo
├── Iniciar.cmd                  # Atalho para abrir Vigia-4.3.exe
├── requirements.txt             # Dependências Python
├── .gitignore                   # Ignora dados locais, logs e builds
└── docs/
    └── screenshots/
        └── visao-geral.png      # Captura de tela da interface
```

## Requisitos

- **Windows 10 ou 11** (usa APIs nativas do Windows, PowerShell, `netstat`, `arp`, `tasklist` e WinGet).
- **Python 3.10+** (para executar a partir do código-fonte).
- Bibliotecas Python:
  - `Pillow` (ícones e elementos gráficos)
  - `reportlab` (exportação de relatórios em PDF)

## Como executar pelo código-fonte

```powershell
# 1. Clone o repositório
git clone https://github.com/SEU-USUARIO/vigia.git
cd vigia

# 2. (Opcional) Crie e ative um ambiente virtual
python -m venv .venv
.venv\Scripts\activate

# 3. Instale as dependências
pip install -r requirements.txt

# 4. Inicie o Vigia
pythonw Vigia.pyw
```

> **Dica:** para usar a versão portátil compilada (`Vigia-4.3.exe`) ou o instalador (`Instalar-Vigia.exe`), publique os arquivos `.exe` na aba **Releases** do repositório e execute `Iniciar.cmd` ou diretamente o executável.

## Gerando o executável com PyInstaller

```powershell
pip install pyinstaller
pyinstaller --noconsole --onefile --icon=Vigia.ico --name=Vigia-4.3 Vigia.pyw
```

O executável será gerado em `dist/Vigia-4.3.exe`.

## Privacidade e rede

- O histórico local (`Vigia.sqlite`), eventos (`Eventos.jsonl`), preferências (`Preferencias.json`) e estado de segurança (`Seguranca.json`) são gravados na mesma pasta do programa e **não devem ser enviados para repositórios públicos** (já ignorados no `.gitignore`).
- Recursos que acessam a internet:
  - Teste de velocidade (Cloudflare);
  - Medição de estabilidade (ping opcional para `1.1.1.1`, somente após autorização);
  - Consulta externa de IP (RDAP);
  - Busca/atualização de pacotes via WinGet;
  - Verificação de certificados/assinaturas pelo Windows.

## Licença

Adicione aqui a licença desejada (por exemplo, MIT) e um arquivo `LICENSE` na raiz do repositório.
