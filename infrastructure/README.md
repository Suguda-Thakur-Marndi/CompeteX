# Infrastructure Notes

- `postgres/init.sql`: Ensures `pgcrypto` is enabled during initial PostgreSQL volume creation.
- Root `docker-compose.yml`: Orchestrates `postgres`, `redis`, `backend`, and `frontend` over an internal Compose bridge network using Docker service names (`postgres`, `redis`).
- Persistent named volumes: `postgres_data`, `redis_data`, and `frontend_node_modules`.
