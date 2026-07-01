import { z } from "zod";

export const UserSchema = z.object({
  id: z.string().uuid(),
  email: z.string().email(),
  workspace_id: z.string().uuid(),
  created_at: z.string()
});
export type User = z.infer<typeof UserSchema>;

export const WorkspaceSchema = z.object({
  id: z.string().uuid(),
  name: z.string(),
  owner_id: z.string().uuid(),
  created_at: z.string()
});
export type Workspace = z.infer<typeof WorkspaceSchema>;

export const ProjectSchema = z.object({
  id: z.string().uuid(),
  user_id: z.string().uuid(),
  workspace_id: z.string().uuid(),
  title: z.string().max(100),
  script: z.string().min(50).max(2000),
  duration: z.number(),
  aspect_ratio: z.enum(["16:9", "9:16", "1:1"]),
  style: z.string(),
  created_at: z.string()
});
export type Project = z.infer<typeof ProjectSchema>;

export const JobStatus = z.enum([
  "created",
  "queued",
  "researching",
  "research_complete",
  "planning",
  "planning_complete",
  "generating_assets",
  "assets_complete",
  "rendering",
  "completed",
  "failed"
]);
export type JobStatusType = z.infer<typeof JobStatus>;

export const JobStatusHistorySchema = z.object({
  id: z.string().uuid(),
  job_id: z.string().uuid(),
  from_status: JobStatus.nullable(),
  to_status: JobStatus,
  transition_time: z.string(),
  reason: z.string().nullable()
});
export type JobStatusHistory = z.infer<typeof JobStatusHistorySchema>;

export const JobSchema = z.object({
  id: z.string().uuid(),
  project_id: z.string().uuid(),
  workspace_id: z.string().uuid(),
  status: JobStatus,
  queued_reason: z.string().nullable(),
  celery_task_id: z.string().nullable(),
  failure_stage: z.string().nullable(),
  failure_reason: z.string().nullable(),
  created_at: z.string(),
  updated_at: z.string(),
  status_history: z.array(JobStatusHistorySchema).optional()
});
export type Job = z.infer<typeof JobSchema>;

export const GeneratedAssetType = z.enum([
  "image",
  "video_clip",
  "voiceover",
  "music",
  "subtitle_file",
  "composite_video"
]);
export type GeneratedAssetTypeType = z.infer<typeof GeneratedAssetType>;

export const GeneratedAssetSchema = z.object({
  id: z.string().uuid(),
  job_id: z.string().uuid(),
  scene_id: z.string().uuid().nullable(),
  asset_type: GeneratedAssetType,
  generator_name: z.string(),
  storage_path: z.string(),
  generation_cost: z.string(),
  status: z.string(),
  created_at: z.string()
});
export type GeneratedAsset = z.infer<typeof GeneratedAssetSchema>;

export const ApiKeySchema = z.object({
  id: z.string().uuid(),
  name: z.string(),
  prefix: z.string(),
  created_at: z.string(),
  expires_at: z.string().nullable()
});
export type ApiKey = z.infer<typeof ApiKeySchema>;

export const TokenResponseSchema = z.object({
  access_token: z.string(),
  token_type: z.string(),
  expires_in: z.number().optional()
});
export type TokenResponse = z.infer<typeof TokenResponseSchema>;
