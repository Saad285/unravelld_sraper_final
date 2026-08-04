# Module 6.6: AI Stylist Chatbot (RAG & Hybrid Search)

![LangChain](https://img.shields.io/badge/LangChain-Integration-blue?style=for-the-badge&logo=chainlink)
![OpenAI GPT-4o](https://img.shields.io/badge/openai_OpenAI GPT-4o-LLM-orange?style=for-the-badge&logo=openai)
![Supabase](https://img.shields.io/badge/Supabase-pgvector-green?style=for-the-badge&logo=supabase)

Welcome to the documentation for **Module 7 (formerly 6.6): AI Stylist Chatbot**. This module is the crowning intelligence feature of **StyleScout Pakistan**. It acts as a conversational personal shopper that understands complex fashion queries in both English and Roman Urdu, and fetches highly accurate products using a dual-embedding hybrid search architecture.

---

## 1. Core Architecture

The AI Stylist is built upon a **Retrieval-Augmented Generation (RAG)** pipeline orchestrated entirely by **LangChain**. 

Instead of relying on a single vector space, StyleScout uses a **Hybrid Search (Cross-Modal)** mechanism. When a user sends a message, the system searches the database across two completely different mathematical dimensions and merges the results to find the absolute best match.

### 1.1 The Hybrid Search Logic
- **Visual Vector Space (512-dim):** Powered by `Marqo-FashionCLIP`. It looks for visual aesthetic matches (e.g., color, pattern, cut).
- **Text Vector Space (1536-dim):** Powered by `OpenAI text-embedding-3-small`. It looks for semantic and abstract matches (e.g., "cheap", "wedding", "summer").

By using a custom SQL RPC function (`hybrid_match_products`) in **Supabase pgvector**, we combine the scores of both vector spaces to rank products perfectly.

---

## 2. System Flow Diagram

The following Mermaid diagram illustrates the exact flow of a user's message from the Flutter App, through the LangChain pipeline, down to the database, and back.

```mermaid
sequenceDiagram
    participant User as Flutter App
    participant LC as LangChain (Node.js/Python)
    participant LLM as OpenAI GPT-4o Pro (LLM)
    participant Emb as Embeddings (OpenAI & Marqo)
    participant DB as Supabase (pgvector)
    
    User->>LC: "I need a red wedding dress under 10k"
    
    rect rgb(30, 40, 60)
        Note over LC,DB: Step 1: Long-Term Memory Retrieval
        LC->>Emb: Embed User ID & Query
        Emb-->>LC: Text Vector (1536d)
        LC->>DB: get_user_context(vector)
        DB-->>LC: "User dislikes unstitched clothes"
    end
    
    rect rgb(30, 50, 40)
        Note over LC,DB: Step 2: Hybrid Product Search
        LC->>Emb: Encode Text (OpenAI 1536d)
        LC->>Emb: Encode Visual Concept (Marqo 512d)
        Emb-->>LC: [Text Vector], [Visual Vector]
        
        LC->>DB: hybrid_match_products(visual_vec, text_vec, weights)
        DB-->>LC: Top 5 Best Matching Products
    end
    
    rect rgb(50, 30, 50)
        Note over LC,LLM: Step 3: LLM Generation (OpenAI GPT-4o)
        LC->>LLM: Prompt = Context + Top 5 Products + User Query
        LLM-->>LC: Conversational Response (Urdu/English)
    end
    
    LC-->>User: "Yeh lijiye! 3 stitched red dresses jo 10k se kam hain..." (Includes Product UI Cards)
```

---

## 3. LangChain Pipeline Details

The LangChain orchestrator is responsible for tying these API calls together cleanly. The pipeline consists of the following chains:

### A. Memory Chain (`stylescout_user_memory`)
Retrieves the user's past preferences (e.g., preferred sizes, disliked brands) using the `get_user_context` SQL function. This ensures the Chatbot behaves like a real personal stylist who *remembers* the client.

### B. Dual-Embedder Chain
Forks the user's query into two simultaneous API calls:
1. **OpenAI Embeddings:** For semantic text understanding.
2. **Marqo FashionCLIP Embeddings:** For extracting visual traits.

### C. Supabase Hybrid Retriever
Calls the `hybrid_match_products` function. The weighting can be adjusted dynamically by the LLM. 
- *Example:* If the user says "Show me a dress exactly like this picture", the Visual Weight becomes `0.8` and Text Weight `0.2`. If the user asks a text-heavy question, Text Weight becomes `0.8`.

### D. Generation Chain (OpenAI GPT-4o API)
Uses openai's **OpenAI GPT-4o API** (as defined in the FYP Proposal) to formulate the final conversational response. OpenAI GPT-4o receives the product JSON metadata from Supabase and formats it so the Flutter frontend can render beautiful inline product cards alongside the chat bubble.

---

## 4. Why This Beats Standard E-Commerce Search

| Feature | Standard Search (e.g., Daraz) | StyleScout AI Stylist (Hybrid RAG) |
|---------|-------------------------------|-------------------------------------|
| **Query Type** | Strict Keywords ("red lawn suit") | Natural Language ("Meri dost ki shadi ke liye kuch red dikhao") |
| **Memory** | None | Remembers past sizes, favorite colors, and disliked brands. |
| **Search Method** | Exact Text Match in DB | Cross-Modal (Understands visual concepts AND abstract text constraints). |
| **Results** | A grid of hundreds of mixed items | A conversational reply with 3-5 perfectly curated, highly accurate products. |

---

## 5. Advanced Chatbot Capabilities (FYP Highlights)

The StyleScout AI Stylist goes beyond simple search by implementing advanced LLM orchestration techniques:

### 5.1 Metadata Hard Filtering (Solving Scraper Errors)
To guarantee 100% accuracy, the chatbot uses **LLM Intent Extraction**. If a user searches for "Women's dresses", the LLM extracts the hard constraint (`Gender: Women`). The LangChain orchestrator applies this as a strict SQL `WHERE ml_gender = 'Women'` clause *before* the vector math. This mathematically guarantees that incorrect items (e.g., a Men's shirt falsely tagged by the scraper) are permanently blocked from the results, no matter how high their visual vector score is.

### 5.2 Agentic Workflow & Parallel Tool Calling
If a user requests multiple distinct items in one query (e.g., *"I want a pant and a shirt"*), the LLM acts as an Agent. Instead of blurring the concepts into one meaningless vector, the LLM executes **parallel tool calls**:
1. `search_products(query="pant")`
2. `search_products(query="shirt")`

The LangChain backend merges these distinct searches and presents a complete, coordinated outfit (Module 6.8 Graph-Based Outfit Builder).

### 5.3 Stateful Multi-Turn Memory
The AI Stylist maintains a conversational state. If a user says *"I will pick a pant first, then a shirt"*, the LLM sequences the tasks. It will first show pants, wait for the user to pick one, and *then* run a contextual tool call (`search_products(query="shirt that matches black pants")`). This mimics a real-life personal shopping experience.

### 5.4 Cost Optimization via Prompt Caching
Sending long system instructions and user memory to the OpenAI API on every chat message can consume tokens. The architecture optimizes this by utilizing **OpenAI Assistants API** and **Prompt Caching**. Because the System Prompt and core instructions remain static, OpenAI caches them on their servers, providing a massive discount on token costs and reducing the operational expense of the chatbot to near zero (e.g., $0.15 per 1 Million tokens using `gpt-4o-mini`).

### 5.5 Cross-Brand Size Translation (Resolving Vanity Sizing)
Pakistani fashion brands suffer heavily from "Vanity Sizing" (e.g., a "Small" in Khaadi might measure 19 inches at the chest, which is equivalent to a "Medium" in Sapphire). If a user tells the Chatbot *"My size is Small"*, a traditional system would blindly filter `Size = 'Small'` across all brands, resulting in ill-fitting clothes for the user.

The **StyleScout AI Stylist** solves this using a Mathematical Size Translation Engine:
1. The backend scraper captures the exact measurement tables for every product in the `size_chart_html` field of the DB schema.
2. If a user states they wear "Khaadi Small", the LLM extracts the mathematical measurements (e.g., Chest: 19").
3. When the user asks for a Sapphire dress, the LLM cross-references the 19" measurement against Sapphire's scraped size chart, identifies that it corresponds to "Medium", and searches for Sapphire dresses in "Medium".

This guarantees that the Chatbot acts as a true personal tailor, focusing on actual bodily measurements rather than arbitrary brand tags.

---
*Documented for the StyleScout Pakistan FYP Panel Evaluation.*

