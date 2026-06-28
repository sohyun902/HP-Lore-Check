# 🔮 Harry Potter Lore-Check Pipeline & Dashboard

해리포터 세계관(Lore)의 설정 충돌을 자동으로 검증하고, 지식 그래프(Knowledge Graph)를 통해 인물·아이템·조직 간의 관계 타임라인을 추적하는 Streamlit 기반의 데이터 엔지니어링 및 RAG 파이프라인 대시보드 시스템입니다.

## 핵심 기능 (Key Features)

### 1. 2-Phase 정보 추출 및 정규화 (Information Extraction & Normalization)
* 사용자가 입력한 새로운 시나리오 텍스트를 파싱 및 문장 분할 알고리즘을 통해 분리한 후, Google Gemini API를 통해 엔티티(인물, 아이템, 조직)와 7가지 핵심 클레임을 JSON 형태로 구조화합니다.
* 입력 텍스트 내의 다양한 별칭 및 오표기를 지식 DB 내의 공식 명칭으로 자동 매핑하는 정규화 레이어(`name_mappings.py`)가 적용되어 있습니다.

### 2. 하이브리드 설정 검증 아키텍처 (Hybrid Lore Logic Check)
* **강한 오류 검증 (Neo4j)**: 그래프 DB 상의 인물 생사 상태, 아이템 소유권 이력, 조직 소속 여부 등의 팩트 체인을 추적하여 명시적인 모순을 탐지합니다.
* **약한 오류 검증 (ChromaDB + NLI)**: 아카이브에 적재된 인물의 성격, 사건의 세부 뉘앙스 등 정형화하기 어려운 묘사를 벡터 데이터베이스에서 검색한 후, Cross-Encoder 기반 NLI(자연어 추론) 모델을 통해 모순 확률(Contradiction Score)을 연산합니다.

### 3. 인터랙티브 타임라인 시각화 (Dynamic Knowledge Graph Visualizer)
* 특정 작품 시점(`Movie Series`) 및 세부 이벤트(`Event Index`)에 따른 인물 간 상호작용 네트워크를 Pyvis 및 Streamlit-Agraph 인프라를 사용하여 2D 인터랙티브 그래프망으로 실시간 렌더링합니다.

### 4. 샌드박스 실시간 적재 시뮬레이션 (Realtime Sandbox DB Upsert)
* 검증 결과 이상이 없는 시나리오 본문을 가상의 테스트 타겟 노드(`Movie 999 - Event 999`)에 일괄 반영 및 임베딩 Upsert를 수행하며, 원클릭으로 관련 관계성(Edge)과 벡터 청크를 안전하게 회수(Rollback)할 수 있는 가상 환경을 제공합니다.

---

## 📂 프로젝트 구조 및 명세 (Directory Structure)

```text
.
├── main.py                # Streamlit UI 엔진 및 메인 파이프라인 제어 컨트롤러
├── upload_neo4j.py        # [DB Setup] CSV 데이터를 Neo4j 그래프 DB로 복원/적재
├── llm_prompts.py         # 2-Phase 엔티티 및 로어 클레임 정보 추출 프롬프트 설계
├── lore_validators.py     # Neo4j 규칙 기반 검증 및 Cross-Encoder NLI 모순 검증 엔진
├── scenario_segmentation.py # 시나리오 텍스트 파싱
├── graph_view.py          # 인터랙티브 지식 그래프 시각화 렌더러
├── ChromaDB_utils.py      # ChromaDB 컬렉션 제어, 문장 임베딩 및 리랭커 유틸리티
├── graph_query_utils.py   # 특정 시점의 사건이나 인물 타임라인 조회
├── neo4j_utils.py         # Neo4j 데이터베이스 연결(Driver) 및 세션 관리 유틸리티
├── db_update.py           # 검증 완료 데이터를 Neo4j 및 ChromaDB에 업데이트
├── delete_update.py       # 가상 샌드박스 테스트 데이터 안전 초기화 
├── check_update.py        # 가상 테스트 노드에 적재된 벡터 데이터 확인
├── name_mappings.py       # 데이터 일관성을 위한 원작 인물/아이템 별칭 정규화 딕셔너리
├── keep_alive.py          # Neo4j AuraDB 일시정지 방지용 스크립트
```

## 로컬 실행 방법
본 프로젝트를 로컬 환경에서 실행하기 위해서는 본인의 Google Gemini API Key와 Neo4j AuraDB 인스턴스가 필요합니다.

### 1. 저장소 클론
```bash
git clone https://github.com/sohyun902/lore-check.git
cd lore-check
```
### 2. 가상환경 구성 및 의존성 패키지 설치
본 프로젝트는 Python 3.11.2 환경에서 개발되었습니다.
```bash
# 가상환경 생성
python -m venv venv

# 가상환경 활성화 (Mac / Linux)
source venv/bin/activate
# 가상환경 활성화 (Windows)
venv\Scripts\activate

# 의존성 패키지 설치
pip install -r requirements.txt
```
### 3. 환경 변수 파일(.env) 생성
프로젝트 루트 디렉토리에 `.env` 파일을 생성하고, 본인의 API 키 및 DB 접속 정보를 입력합니다.

```env
GOOGLE_API_KEY="YOUR_API_KEY"
NEO4J_URI="YOUR_NEO4J_URI"
NEO4J_USER="YOUR_NEO4J_USERNAME"
NEO4J_PASSWORD="YOUR_NEO4J_PASSWORD"
```
### 4. 해리포터 지식 그래프 DB 세팅
프로그램을 실행하기 전, 빈 Neo4j 데이터베이스에 해리포터 세계관 데이터를 적재해야 합니다. 
```bash
python upload_neo4j.py
```

### 5. 대시보드 구동
모든 세팅이 완료되면 Streamlit을 통해 대시보드를 실행합니다.
```bash
streamlit run main.py
```
---

## 백엔드 데이터 검증 유틸리티

대시보드 상에서 가상 테스트 데이터를 DB에 반영한 후, CLI 환경에서 적재 상태를 확인하거나 초기화할 수 있는 스크립트입니다.

* ChromaDB 실시간 벡터 청크 적재 상태 점검:
  ```bash
  python check_update.py
  ```
* 가상 샌드박스 반영 데이터 전체 삭제 및 롤백:
  ```bash
  python delete_update.py
  ```
