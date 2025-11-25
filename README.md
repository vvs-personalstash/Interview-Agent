# Interview Agent Scoring API 🤖

A sophisticated AI-powered interview evaluation system with multi-agent scoring pipeline, difficulty-based assessment, and comprehensive analytics.

![Architecture](Architecture.png)

## 🚀 Quick Start

### Installation

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Set your API key
export GEMINI_API_KEY="your-gemini-api-key"

# 3. Run the server
python app.py
```

Server runs at: `http://localhost:5000`

---

## 📋 API Endpoints

### 1️⃣ Score Single Answer

**`POST /score-answer`** - Evaluate a single user's answer with detailed analytics.

### 2️⃣ Rank Multiple Interviewers

**`POST /rank-interviewers`** - Evaluate and rank multiple interviewers across multiple questions.

### 3️⃣ Rank Candidates (Legacy)

**`POST /rank-candidates`** - Rank multiple candidates for a single question.

---

## 🧪 Postman Testing

### How to Run in Postman

1. **Import the Collection**

   - Open Postman
   - Click "Import" button (top left)
   - Select `POSTMAN_COLLECTION.json` from this project
   - Collection will appear in your sidebar

2. **Run Requests**

   - Expand "Interview Agent Scoring API" collection
   - Click on any request (e.g., "Score Single Answer")
   - Click "Send" button
   - View response in the bottom panel

3. **Customize Requests**
   - Edit the request body as needed
   - Change question text, difficulty, category
   - Modify answers to test different scenarios

---

### Test 1: Score Single Answer 📝

```
Method: POST
URL: http://localhost:5000/score-answer
Headers: Content-Type: application/json
Body (raw JSON):
```

```json
{
  "question": {
    "text": "Explain how a hash table works and discuss collision resolution strategies",
    "difficulty": "medium",
    "category": "algorithms",
    "expected_length": 200,
    "expected_time": 300
  },
  "answer": "A hash table is a data structure that uses a hash function to map keys to array indices for O(1) average-case lookup. When two keys hash to the same index (collision), we can use chaining (linked lists at each bucket) or open addressing (probing for next available slot). Common probing methods include linear probing, quadratic probing, and double hashing.",
  "metadata": {
    "user_id": "user123",
    "time_taken": 280,
    "timestamp": "2024-01-15T10:30:00Z"
  }
}
```

**Expected Response:**

```json
{
  "user_id": "user123",
  "score": 4,
  "summary": "Strong understanding with good coverage",
  "improvement": "Could add more examples",
  "confidence": 0.85,
  "breakdown": {
    "base_score": 3.8,
    "correctness": 4,
    "relevance": 4,
    "structure": 4,
    "efficiency": 3
  },
  "analytics": {
    "word_count": 195,
    "depth": "moderate",
    "technical_terms": ["hash function", "collision", "chaining"]
  }
}
```

---

### Test 2: Rank Multiple Interviewers 🏆

```
Method: POST
URL: http://localhost:5000/rank-interviewers
Headers: Content-Type: application/json
Body (raw JSON):
```

```json
{
  "questions": [
    {
      "text": "Explain binary search algorithm",
      "difficulty": "easy",
      "category": "algorithms",
      "expected_length": 150,
      "expected_time": 240
    },
    {
      "text": "Design a URL shortener service",
      "difficulty": "hard",
      "category": "system_design",
      "expected_length": 300,
      "expected_time": 600
    }
  ],
  "interviewers": [
    {
      "id": "int001",
      "name": "Alice Johnson",
      "answers": [
        "Binary search works on sorted arrays by repeatedly dividing the search space in half.",
        "A URL shortener needs hash function, database, redirect service, and caching."
      ]
    },
    {
      "id": "int002",
      "name": "Bob Smith",
      "answers": [
        "Binary search is a search algorithm.",
        "URL shortener converts long URLs to short ones."
      ]
    }
  ]
}
```

**Expected Response:**

```json
{
  "total_interviewers": 2,
  "total_questions": 2,
  "rankings": [
    {
      "interviewer_id": "int001",
      "interviewer_name": "Alice Johnson",
      "overall_score": 4.5,
      "consistency_score": 0.95,
      "category_performance": {
        "algorithms": { "average": 4.0, "count": 1 },
        "system_design": { "average": 5.0, "count": 1 }
      }
    },
    {
      "interviewer_id": "int002",
      "interviewer_name": "Bob Smith",
      "overall_score": 2.5,
      "consistency_score": 0.88
    }
  ]
}
```

---

### Test 3: Rank Candidates 🎯

```
Method: POST
URL: http://localhost:5000/rank-candidates
Headers: Content-Type: application/json
Body (raw JSON):
```

```json
{
  "question": {
    "text": "What is polymorphism in object-oriented programming?",
    "difficulty": "medium",
    "category": "theoretical"
  },
  "candidates": [
    {
      "id": "cand001",
      "answer": "Polymorphism allows objects of different classes to be treated as objects of a common parent class. It enables method overriding and overloading.",
      "metadata": { "user_id": "user1" }
    },
    {
      "id": "cand002",
      "answer": "Polymorphism means many forms.",
      "metadata": { "user_id": "user2" }
    },
    {
      "id": "cand003",
      "answer": "Polymorphism is a core OOP principle enabling objects to take multiple forms. Types include compile-time (method overloading) and runtime (method overriding via inheritance).",
      "metadata": { "user_id": "user3" }
    }
  ]
}
```

**Expected Response (sorted by score):**

```json
[
  {
    "candidate_id": "cand003",
    "score": 5,
    "summary": "Excellent comprehensive answer"
  },
  { "candidate_id": "cand001", "score": 4, "summary": "Good understanding" },
  {
    "candidate_id": "cand002",
    "score": 2,
    "summary": "Superficial explanation"
  }
]
```

---

## 🔧 cURL Commands (Alternative to Postman)

### Score Single Answer

```bash
curl -X POST http://localhost:5000/score-answer \
  -H "Content-Type: application/json" \
  -d '{
    "question": {
      "text": "Explain quicksort algorithm",
      "difficulty": "medium",
      "category": "algorithms"
    },
    "answer": "Quicksort is a divide-and-conquer algorithm that picks a pivot and partitions the array.",
    "metadata": {"user_id": "test_user"}
  }'
```

### Rank Interviewers

```bash
curl -X POST http://localhost:5000/rank-interviewers \
  -H "Content-Type: application/json" \
  -d '{
    "questions": [
      {"text": "What is REST?", "difficulty": "easy", "category": "theoretical"}
    ],
    "interviewers": [
      {"id": "1", "name": "Alice", "answers": ["REST is an architectural style..."]},
      {"id": "2", "name": "Bob", "answers": ["REST is about APIs"]}
    ]
  }'
```

---

## 🏗️ Architecture

### Four-Agent Pipeline

1. **Agent 0 (Rubric Generator)** 📝

   - Creates scoring criteria from the question
   - Considers difficulty and category
   - Defines expected depth and key concepts

2. **Agent A (Evidence Extractor)** 🔍

   - Extracts facts, reasoning, and structure
   - Analyzes code quality and technical depth
   - Counts examples and technical terms

3. **Agent B (Rater)** ⭐

   - Rates on correctness, relevance, structure, efficiency
   - Provides confidence scores
   - Identifies strengths and weaknesses

4. **Agent C (Corrector)** 🎯
   - Applies difficulty multipliers
   - Calculates category-weighted scores
   - Applies penalties and bonuses
   - Returns final 1-5 score

### Project Structure

```
Interview Agent/
├── app.py                  # Main entry point (64 lines)
├── requirements.txt        # Dependencies
├── README.md              # This file
├── Architecture.png       # Architecture diagram
│
└── src/                   # Modular source code
    ├── config.py         # Configuration (143 lines)
    ├── utils.py          # Utilities (175 lines)
    ├── llm_client.py     # LLM client (135 lines)
    ├── agents.py         # Four agents (417 lines)
    ├── services.py       # Business logic (185 lines)
    └── routes.py         # API endpoints (210 lines)
```

---

## ⚙️ Configuration

### Environment Variables

```bash
# Required
export GEMINI_API_KEY="your-api-key"

# Optional
export GEMINI_API_URL="https://generative.googleapis.com/v1/models/your-model:generate"
export LLM_TIMEOUT="20"
export PORT="5000"
export MAX_WORKERS="16"
```

### Difficulty Multipliers

| Difficulty | Multiplier | Effect                                 |
| ---------- | ---------- | -------------------------------------- |
| Easy       | 0.8x       | Easier questions get lower max scores  |
| Medium     | 1.0x       | Standard scoring                       |
| Hard       | 1.3x       | Harder questions get bonus             |
| Expert     | 1.6x       | Expert questions get significant bonus |

### Category Weights

| Category      | Correctness | Relevance | Structure | Efficiency |
| ------------- | ----------- | --------- | --------- | ---------- |
| Algorithms    | 40%         | 25%       | 20%       | 15%        |
| System Design | 30%         | 30%       | 25%       | 15%        |
| Behavioral    | 25%         | 35%       | 30%       | 10%        |
| Coding        | 35%         | 25%       | 20%       | 20%        |
| Theoretical   | 40%         | 30%       | 20%       | 10%        |
| Default       | 32%         | 28%       | 25%       | 15%        |

---

## 📊 Features

✅ **Multi-Agent Scoring** - Four specialized agents for comprehensive evaluation
✅ **Difficulty-Based Scoring** - Adjusts scores based on question complexity
✅ **Category-Specific Weights** - Different criteria emphasis per question type
✅ **Comprehensive Analytics** - Word count, depth, code quality, technical terms
✅ **Concurrent Processing** - Handles multiple requests in parallel
✅ **Time Analysis** - Compares actual vs expected time with penalties/bonuses
✅ **Confidence Scores** - AI confidence in its evaluation
✅ **Detailed Breakdowns** - Shows all scoring components
✅ **RESTful API** - Clean, well-documented endpoints
✅ **Production-Ready** - Modular architecture, error handling, type hints

---

## 🚀 Production Deployment

### Using Gunicorn (Recommended)

```bash
pip install gunicorn
gunicorn -w 4 -b 0.0.0.0:5000 "app:create_app()"
```

### Using Docker

```dockerfile
FROM python:3.9-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
CMD ["python", "app.py"]
```

```bash
docker build -t interview-agent .
docker run -p 5000:5000 -e GEMINI_API_KEY=your-key interview-agent
```

---

## 📝 License

MIT License

---

## 🤝 Support

For issues or questions, please open an issue on GitHub or contact the development team.
