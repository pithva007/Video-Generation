#!/bin/bash

# Quick Registration and Login Script
# This will create an account and show you how to access the generate page

echo "🎬 AI Video Platform - Quick Setup"
echo "=================================="
echo ""

# Generate a simple test account
EMAIL="admin@test.com"
PASSWORD="Admin123456"
NAME="Admin User"

echo "📝 Registering account..."
echo "   Email: $EMAIL"
echo "   Password: $PASSWORD"
echo ""

# Register the user
REGISTER_RESPONSE=$(curl -s -X POST "http://localhost:8000/api/v1/auth/register" \
  -H "Content-Type: application/json" \
  -d "{
    \"email\": \"$EMAIL\",
    \"password\": \"$PASSWORD\",
    \"full_name\": \"$NAME\"
  }")

# Check if registration was successful
if echo "$REGISTER_RESPONSE" | grep -q "access_token"; then
    echo "✅ Account created successfully!"
    
    # Extract token
    TOKEN=$(echo "$REGISTER_RESPONSE" | python3 -c "import json,sys; print(json.load(sys.stdin).get('access_token',''))" 2>/dev/null)
    
    if [ -n "$TOKEN" ]; then
        echo ""
        echo "✅ Logged in automatically!"
        echo ""
        echo "🎯 NOW YOU CAN ACCESS:"
        echo "=================================="
        echo ""
        echo "1. Login page:"
        echo "   http://localhost:3000/login"
        echo ""
        echo "   Login with:"
        echo "   Email: $EMAIL"
        echo "   Password: $PASSWORD"
        echo ""
        echo "2. After login, you'll be redirected to:"
        echo "   http://localhost:3000/generate"
        echo ""
        echo "3. Or manually go to dashboard:"
        echo "   http://localhost:3000/studio"
        echo ""
        echo "=================================="
        echo ""
        echo "🎬 NOW OPEN YOUR BROWSER AND GO TO:"
        echo ""
        echo "   👉 http://localhost:3000/login"
        echo ""
        echo "   Then use the credentials above!"
        echo ""
    fi
elif echo "$REGISTER_RESPONSE" | grep -q "already exists"; then
    echo "ℹ️  Account already exists! You can login now."
    echo ""
    echo "🎯 GO TO LOGIN PAGE:"
    echo "   http://localhost:3000/login"
    echo ""
    echo "   Login with:"
    echo "   Email: $EMAIL"
    echo "   Password: $PASSWORD"
    echo ""
else
    echo "❌ Registration failed. Response:"
    echo "$REGISTER_RESPONSE"
    echo ""
    echo "Try registering manually at: http://localhost:3000/register"
fi
