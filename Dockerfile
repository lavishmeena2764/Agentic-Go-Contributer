FROM python:3.11-slim

# Install system dependencies
RUN apt-get update && apt-get install -y \
    git \
    curl \
    ripgrep \
    && rm -rf /var/lib/apt/lists/*

# Install Go
ENV GO_VERSION=1.22.4
RUN curl -sSL "https://go.dev/dl/go${GO_VERSION}.linux-amd64.tar.gz" \
    | tar -C /usr/local -xz
ENV PATH="/usr/local/go/bin:${PATH}"

# Install golangci-lint
RUN curl -sSfL https://raw.githubusercontent.com/golangci/golangci-lint/master/install.sh \
    | sh -s -- -b /usr/local/bin v1.59.1

# Install goimports
RUN go install golang.org/x/tools/cmd/goimports@latest
ENV PATH="/root/go/bin:${PATH}"

# Install uv
RUN curl -LsSf https://astral.sh/uv/install.sh | sh
ENV PATH="/root/.local/bin:${PATH}"

WORKDIR /app

# Copy project files
COPY pyproject.toml .
COPY src/ src/
COPY config/ config/
COPY .env.example .env.example

# Install Python dependencies
RUN uv sync

ENTRYPOINT ["uv", "run"]
CMD ["go-contributor", "--help"]
