# LLM Judge System - Memory Footprint & Scaling Analysis

## Current Memory Footprint (Single Task)

### Container Memory Usage
- **Judge App (Python + Celery)**: ~394 MB
- **Redis**: ~9 MB
- **Total Base**: ~403 MB

### Per-Task Memory Breakdown

#### 1. **Uploaded Files** (per task)
- `result.json`: ~35 KB (trace file)
- `jira_final.db`: ~1.6 MB (SQLite database)
- **Total per task**: ~1.64 MB

#### 2. **Generated Report** (per task)
- `report.md`: ~10 KB (analysis output)

#### 3. **In-Memory Processing** (active task)
- LangGraph state: ~5-10 MB
- Claude API responses: ~2-5 MB (with extended thinking)
- Tool execution buffers: ~1-2 MB
- **Total per active task**: ~8-17 MB

#### 4. **Celery Task Metadata** (per task)
- Task state in Redis: ~1-2 KB
- Result storage: ~10-20 KB (includes report)
- **Total per task**: ~20-25 KB

---

## Scaling Scenarios

### Scenario 1: Small Scale (10-50 tasks/day)
**Configuration:**
- Workers: 4 (default)
- Concurrent tasks: 4
- Memory requirement: **2 GB RAM**

**Breakdown:**
- Base containers: 403 MB
- 4 active tasks: 4 × 17 MB = 68 MB
- 50 stored results: 50 × 1.65 MB = 82.5 MB
- Buffer: 500 MB
- **Total: ~1.05 GB** (2 GB recommended)

---

### Scenario 2: Medium Scale (100-500 tasks/day)
**Configuration:**
- Workers: 8-16
- Concurrent tasks: 8-16
- Memory requirement: **4-8 GB RAM**

**Breakdown:**
- Base containers: 403 MB
- 16 active tasks: 16 × 17 MB = 272 MB
- 500 stored results: 500 × 1.65 MB = 825 MB
- Redis overhead: 200 MB
- Buffer: 1 GB
- **Total: ~2.7 GB** (4-8 GB recommended)

**Optimizations needed:**
- Implement result cleanup (delete after 24h)
- Use Redis expiration for completed tasks
- Mount `/app/temp_data` to host for persistence

---

### Scenario 3: Large Scale (1000+ tasks/day)
**Configuration:**
- Workers: 32-64 (multiple containers)
- Concurrent tasks: 32-64
- Memory requirement: **16-32 GB RAM**

**Breakdown:**
- Base containers: 403 MB × N instances
- 64 active tasks: 64 × 17 MB = 1.09 GB
- 5000 stored results: 5000 × 1.65 MB = 8.25 GB
- Redis overhead: 500 MB
- Buffer: 2 GB
- **Total: ~12 GB** (16-32 GB recommended)

**Required changes:**
1. **Horizontal scaling** (multiple judge-app containers)
2. **Persistent storage** for temp_data
3. **Result cleanup policy**
4. **Redis persistence** configuration
5. **Load balancer** for API requests

---

## Memory Optimization Strategies

### 1. **Automatic Cleanup** (Recommended)
Add cleanup job to delete old results:

```python
@celery_app.task
def cleanup_old_results():
    """Delete results older than 24 hours"""
    cutoff = time.time() - 86400  # 24 hours
    for dir in os.listdir("/app/temp_data"):
        path = f"/app/temp_data/{dir}"
        if os.path.getctime(path) < cutoff:
            shutil.rmtree(path)
```

**Memory saved**: ~1.65 MB per deleted task

---

### 2. **Redis Result Expiration**
Configure Celery to expire results:

```python
# In src/config.py
result_expires = 86400  # 24 hours
```

**Memory saved**: ~20 KB per expired task in Redis

---

### 3. **Stream Large Files**
Instead of loading entire trace files in memory:

```python
# Stream file processing for large traces
def process_large_trace(file_path):
    with open(file_path, 'r') as f:
        for chunk in iter(lambda: f.read(4096), ''):
            # Process chunk
            pass
```

**Memory saved**: Variable (depends on trace size)

---

### 4. **Reduce Worker Prefetch**
Already configured to 1 (optimal for long-running tasks):

```python
worker_prefetch_multiplier = 1
```

**Memory saved**: Prevents hoarding tasks in memory

---

### 5. **Compress Stored Results**
Compress reports before storing:

```python
import gzip

with gzip.open(f"{output_path}.gz", 'wt') as f:
    f.write(report)
```

**Memory saved**: ~70% reduction (10 KB → 3 KB per report)

---

## Scaling Configuration Examples

### Docker Compose - Medium Scale (8 workers)

```yaml
version: '3.8'

services:
  redis:
    image: redis:alpine
    restart: always
    command: redis-server --maxmemory 512mb --maxmemory-policy allkeys-lru

  judge-app:
    build: .
    environment:
      - ANTHROPIC_API_KEY=${ANTHROPIC_API_KEY}
      - CELERY_CONCURRENCY=8
    ports:
      - "8000:8000"
    volumes:
      - /Users/ipriyam26/Programming/claude/master:/app/jira_mcp_codebase:ro
      - ./temp_data:/app/temp_data:rw  # Persist to host
    depends_on:
      - redis
    deploy:
      resources:
        limits:
          memory: 4G
        reservations:
          memory: 2G
```

---

### Docker Compose - Large Scale (Multiple Instances)

```yaml
version: '3.8'

services:
  redis:
    image: redis:alpine
    restart: always
    command: redis-server --maxmemory 2gb --maxmemory-policy allkeys-lru
    volumes:
      - redis-data:/data

  judge-app-1:
    build: .
    environment:
      - ANTHROPIC_API_KEY=${ANTHROPIC_API_KEY}
      - CELERY_CONCURRENCY=16
    ports:
      - "8001:8000"
    volumes:
      - /Users/ipriyam26/Programming/claude/master:/app/jira_mcp_codebase:ro
      - ./temp_data:/app/temp_data:rw
    depends_on:
      - redis
    deploy:
      resources:
        limits:
          memory: 8G

  judge-app-2:
    build: .
    environment:
      - ANTHROPIC_API_KEY=${ANTHROPIC_API_KEY}
      - CELERY_CONCURRENCY=16
    ports:
      - "8002:8000"
    volumes:
      - /Users/ipriyam26/Programming/claude/master:/app/jira_mcp_codebase:ro
      - ./temp_data:/app/temp_data:rw
    depends_on:
      - redis
    deploy:
      resources:
        limits:
          memory: 8G

  nginx:
    image: nginx:alpine
    ports:
      - "8000:80"
    volumes:
      - ./nginx.conf:/etc/nginx/nginx.conf:ro
    depends_on:
      - judge-app-1
      - judge-app-2

volumes:
  redis-data:
```

---

## Cost Analysis (Memory-based)

### Cloud Provider Estimates (per month)

| Scale | Workers | RAM | AWS EC2 | GCP Compute | Azure VM |
|-------|---------|-----|---------|-------------|----------|
| Small | 4 | 2 GB | t3.small ($15) | e2-small ($13) | B1s ($9) |
| Medium | 16 | 8 GB | t3.large ($60) | e2-standard-2 ($49) | B2s ($37) |
| Large | 64 | 32 GB | t3.2xlarge ($240) | e2-standard-8 ($195) | D4s v3 ($175) |

*Note: Prices are approximate and exclude network/storage costs*

---

## Monitoring Recommendations

### 1. **Memory Metrics to Track**
```python
import psutil

@app.get("/metrics")
def get_metrics():
    return {
        "memory_percent": psutil.virtual_memory().percent,
        "memory_available_mb": psutil.virtual_memory().available / 1024 / 1024,
        "active_tasks": len(celery_app.control.inspect().active() or {}),
        "temp_data_size_mb": get_dir_size("/app/temp_data") / 1024 / 1024
    }
```

### 2. **Alerts**
- Memory usage > 80%
- Temp data size > 10 GB
- Queue length > 100 tasks
- Worker crashes

---

## Summary & Recommendations

### Current Setup (Good for):
- ✅ 10-50 tasks/day
- ✅ 4 concurrent tasks
- ✅ ~2 GB RAM

### To Scale to 100-500 tasks/day:
1. Increase workers to 8-16
2. Allocate 4-8 GB RAM
3. Implement automatic cleanup
4. Mount temp_data to host
5. Configure Redis expiration

### To Scale to 1000+ tasks/day:
1. Deploy multiple judge-app instances
2. Use load balancer (nginx)
3. Allocate 16-32 GB RAM total
4. Implement distributed storage (S3/GCS)
5. Use Redis cluster for high availability
6. Monitor memory metrics continuously

### Critical Memory Bottlenecks:
1. **Temp data accumulation** (1.65 MB per task)
   - Solution: Automatic cleanup after 24h
2. **Redis result storage** (20 KB per task)
   - Solution: Set result_expires = 86400
3. **Active task memory** (17 MB per task)
   - Solution: Limit concurrent workers based on available RAM

### Formula for Max Concurrent Tasks:
```
Max Tasks = (Available RAM - 1GB buffer - 403MB base) / 17MB
```

Example:
- 8 GB RAM → (8000 - 1000 - 403) / 17 = **388 concurrent tasks**
- 16 GB RAM → (16000 - 1000 - 403) / 17 = **859 concurrent tasks**


