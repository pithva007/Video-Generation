# Quick Deployment Guide

## 🚀 Deploy to Railway (Recommended - 15 minutes)

### Step 1: Prepare Railway Account
1. Go to [railway.app](https://railway.app)
2. Sign up with GitHub (connects your repo automatically)
3. You get $5 free credit monthly

### Step 2: Deploy Backend + Services

1. **Create New Project**
   - Click "New Project"
   - Select "Deploy from GitHub repo"
   - Choose `Video-Generation` repository
   - Railway will auto-detect `railway.json` and create all services

2. **Configure Backend Service**
   
   Click on the `backend` service and add these environment variables:
   
   ```bash
   # Required - Copy from your .env file
   HF_TOKEN=<your-hf-token>
   GROQ_API_KEY=<your-groq-api-key>
   GEMINI_API_KEY=<your-gemini-api-key>
   REPLICATE_API_TOKEN=<your-replicate-api-token>
   TAVILY_API_KEY=<your-tavily-api-key>
   PEXELS_API_KEY=<your-pexels-api-key>
   PIXABAY_API_KEY=<your-pixabay-api-key>
   
   # Generate new JWT secret for production
   JWT_SECRET=<run: python -c "import secrets; print(secrets.token_hex(32))">
   
   # Railway auto-provides these
   DATABASE_URL=${{Postgres.DATABASE_URL}}
   REDIS_URL=${{Redis.REDIS_URL}}
   CELERY_BROKER_URL=${{Redis.REDIS_URL}}
   CELERY_RESULT_BACKEND=${{Redis.REDIS_URL}}
   
   # Production settings
   ENVIRONMENT=production
   DEBUG=false
   LOG_LEVEL=INFO
   
   # Storage (use Railway's internal MinIO)
   STORAGE_PROVIDER=s3
   STORAGE_ENDPOINT=${{Minio.RAILWAY_PRIVATE_DOMAIN}}:9000
   STORAGE_ACCESS_KEY=minioadmin
   STORAGE_SECRET_KEY=minioadmin
   STORAGE_BUCKET_NAME=video-generation-assets
   STORAGE_SECURE=false
   
   # Providers
   LLM_PROVIDER=groq
   LLM_MODEL=openai/gpt-oss-120b
   VIDEO_PROVIDER=hf_space
   HF_VIDEO_SPACES=Lightricks/ltx-video-distilled
   TTS_PROVIDER=kokoro_local
   IMAGE_PROVIDER=auto
   MUSIC_PROVIDER=local_library
   ```

3. **Configure Worker Service**
   
   Add same environment variables as backend (Railway allows copying)

4. **Wait for Services to Deploy**
   - Postgres, Redis, MinIO start automatically
   - Backend and Worker will build from Dockerfile
   - Takes ~5-10 minutes

### Step 3: Run Database Migrations

1. Go to backend service → "Settings" → "Service" → scroll to "Start Command"
2. Temporarily change to: `alembic -c configs/alembic.ini upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`
3. Redeploy backend
4. After migration runs, change back to: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`

### Step 4: Deploy Frontend

1. **Add New Service** in same Railway project
2. Select "Deploy from GitHub repo" → same repository
3. Set **Root Directory**: `frontend`
4. Add environment variables:
   ```bash
   NEXT_PUBLIC_BACKEND_URL=https://<your-backend-service>.railway.app
   ```
5. Railway will auto-detect Next.js and deploy

### Step 5: Test Your Deployment

1. Open your frontend URL: `https://<frontend-service>.railway.app`
2. Go to Generate page
3. Create a test video
4. Check Jobs page to see video generation progress

## 📊 Expected Costs

Railway pricing (after $5 free credit):
- **Postgres**: ~$5/month (shared CPU, 256MB RAM)
- **Redis**: ~$5/month (shared CPU, 256MB RAM)
- **MinIO**: ~$5/month (1GB storage)
- **Backend**: ~$10-15/month (depends on traffic)
- **Worker**: ~$10-15/month (depends on job volume)
- **Frontend**: ~$5/month (static + serverless)

**Total**: ~$40-50/month

**Free tier**: First $5 covers light usage for learning/testing

## 🔧 Alternative: Render (Similar Process)

1. Go to [render.com](https://render.com)
2. Create new **Web Service** for backend
3. Create new **Background Worker** for worker
4. Create new **Static Site** for frontend
5. Add Postgres and Redis from Render's native services
6. Similar environment variable setup

## ⚠️ Important Notes

1. **HuggingFace Quota**: Free tier = 2 min/day. Consider upgrading to PRO ($9/month) for 40 min/day
2. **Storage**: MinIO works but for production scale, use AWS S3, Cloudflare R2, or Backblaze B2
3. **Domain**: Railway gives you `*.railway.app`, but you can connect custom domain
4. **Monitoring**: Check Railway logs for errors during video generation
5. **Scaling**: Can upgrade Railway plan if you need more resources

## 🐛 Troubleshooting

**Backend won't start:**
- Check logs in Railway dashboard
- Verify DATABASE_URL is properly set
- Ensure alembic migrations ran

**Worker not processing jobs:**
- Check REDIS_URL connection
- Verify CELERY_BROKER_URL matches REDIS_URL
- Check worker logs for HuggingFace quota errors

**Frontend can't connect to backend:**
- Verify NEXT_PUBLIC_BACKEND_URL points to backend URL
- Check CORS settings in backend (should allow your frontend domain)
- Backend must have public URL exposure enabled

**Video generation fails:**
- Check HuggingFace quota (see worker logs)
- Verify HF_TOKEN is valid
- Check GROQ_API_KEY for script generation

## 📝 Post-Deployment Checklist

- [ ] Backend health check: `https://your-backend.railway.app/api/v1/health`
- [ ] Frontend loads at: `https://your-frontend.railway.app`
- [ ] Generate test video successfully
- [ ] Video playback works in browser
- [ ] Check Railway metrics for resource usage
- [ ] Set up custom domain (optional)
- [ ] Enable Railway notifications for deployment errors
- [ ] Consider re-enabling authentication for production security

## 🎯 Next Steps

1. Monitor your first few video generations
2. Check Railway billing to understand costs
3. Consider HuggingFace PRO if hitting quota limits
4. Add custom domain for professional URL
5. Set up monitoring/alerting (Railway has built-in metrics)

---

**Need help?** Check Railway logs in dashboard or ask in Railway Discord community.
