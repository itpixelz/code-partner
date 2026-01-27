#!/bin/bash
# Safety scan script for pre-commit and CI
# Detects potential credential leaks and sensitive data before commit

set -e

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo "=========================================="
echo "  Code Partner - Public Safety Scan"
echo "=========================================="
echo ""

FAILED=0

# Function to search and report
search_pattern() {
    local pattern="$1"
    local description="$2"
    local exclude_pattern="${3:-}"

    if [ -n "$exclude_pattern" ]; then
        results=$(grep -rn "$pattern" --include="*.py" --include="*.yaml" --include="*.yml" --include="*.json" --include="*.md" . 2>/dev/null | grep -v "$exclude_pattern" | grep -v ".venv/" | grep -v "__pycache__" | grep -v ".git/" || true)
    else
        results=$(grep -rn "$pattern" --include="*.py" --include="*.yaml" --include="*.yml" --include="*.json" --include="*.md" . 2>/dev/null | grep -v ".venv/" | grep -v "__pycache__" | grep -v ".git/" || true)
    fi

    if [ -n "$results" ]; then
        echo -e "${RED}[FAIL]${NC} $description"
        echo "$results" | head -10
        if [ $(echo "$results" | wc -l) -gt 10 ]; then
            echo "  ... and more matches"
        fi
        echo ""
        FAILED=1
    else
        echo -e "${GREEN}[PASS]${NC} $description"
    fi
}

# Function to check for files that shouldn't exist
check_file_exists() {
    local pattern="$1"
    local description="$2"

    files=$(find . -name "$pattern" -not -path "./.venv/*" -not -path "./.git/*" 2>/dev/null || true)

    if [ -n "$files" ]; then
        echo -e "${RED}[FAIL]${NC} $description"
        echo "$files"
        echo ""
        FAILED=1
    else
        echo -e "${GREEN}[PASS]${NC} $description"
    fi
}

echo "Checking for credentials and secrets..."
echo "------------------------------------------"

# API Keys and Tokens
search_pattern "sk-[a-zA-Z0-9]\{20,\}" "OpenAI API keys (sk-*)"
search_pattern "sk-ant-[a-zA-Z0-9]\{20,\}" "Anthropic API keys (sk-ant-*)"
search_pattern "ghp_[a-zA-Z0-9]\{36\}" "GitHub Personal Access Tokens"
search_pattern "gho_[a-zA-Z0-9]\{36\}" "GitHub OAuth Tokens"
search_pattern "Bearer [a-zA-Z0-9_-]\{20,\}" "Bearer tokens" "example"

# Passwords and secrets
search_pattern "password\s*=\s*['\"][^'\"]\+['\"]" "Hardcoded passwords" "example\|test\|dummy\|placeholder"
search_pattern "secret\s*=\s*['\"][^'\"]\+['\"]" "Hardcoded secrets" "example\|test\|dummy\|placeholder"
search_pattern "api_key\s*=\s*['\"][^'\"]\+['\"]" "Hardcoded API keys" "example\|test\|dummy\|placeholder\|env\|config"

echo ""
echo "Checking for sensitive files..."
echo "------------------------------------------"

# Sensitive files
check_file_exists ".env" "Environment files (.env)"
check_file_exists ".env.*" "Environment variant files (.env.*)"
check_file_exists "*.pem" "PEM certificate files"
check_file_exists "*.key" "Private key files"
check_file_exists "*_rsa" "RSA key files"
check_file_exists "credentials.json" "Credentials files"
check_file_exists "secrets.yaml" "Secrets YAML files"
check_file_exists "secrets.json" "Secrets JSON files"

echo ""
echo "Checking for personal/company identifiers..."
echo "------------------------------------------"

# Personal identifiers (customize these for your organization)
search_pattern "@[a-zA-Z0-9.-]\+\.[a-zA-Z]\{2,\}" "Email addresses" "example\.com\|example\.org\|users\.noreply\.github\.com\|@pytest\|@dataclass\|@property\|@staticmethod\|@classmethod\|@abstractmethod\|@override\|@functools\|@contextlib\|@typing\|@patch\|@mock"

echo ""
echo "Checking for debug/dev artifacts..."
echo "------------------------------------------"

# Debug artifacts
search_pattern "pdb\.set_trace\|breakpoint()" "Debug breakpoints"
search_pattern "print(.*DEBUG\|TODO.*print\|FIXME.*print" "Debug print statements"
search_pattern "console\.log" "JavaScript console.log (if applicable)" "quality_scorer\|STUB_PATTERNS\|\.md:"

echo ""
echo "=========================================="
if [ $FAILED -eq 0 ]; then
    echo -e "${GREEN}  All safety checks passed!${NC}"
    echo -e "${GREEN}  Safe for public commit.${NC}"
else
    echo -e "${RED}  Safety checks FAILED!${NC}"
    echo -e "${RED}  Please review and fix issues above.${NC}"
    echo ""
    echo "  If a match is a false positive, you can:"
    echo "  1. Add it to the exclude pattern in this script"
    echo "  2. Use 'git commit --no-verify' (not recommended)"
fi
echo "=========================================="

exit $FAILED
