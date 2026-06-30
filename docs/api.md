# REST API Specifications (V1)

This document details the interface contracts, endpoints, request schemas, and response profiles for the API gateway.

---

## 1. Authentication
All endpoints except `/auth/login` require an HTTP header token:
```http
Authorization: Bearer <JWT_TOKEN>
```

---

## 2. API Endpoint Registry

### Create Project
Instantiates a new short-form video creation workspace.
* **Method**: `POST`
* **Path**: `/api/v1/projects`
* **Request Header**: `Authorization: Bearer <token>`
* **Request Payload**:
  ```json
  {
    "title": "Quantum Computing Explained",
    "script": "Quantum computing is a rapidly-emerging technology that harnesses the laws of quantum mechanics to solve problems too complex for classical computers...",
    "duration": 30.0,
    "aspect_ratio": "9:16",
    "style": "cinematic"
  }
  ```
* **Success Response**: `201 Created`
  ```json
  {
    "id": "proj_01J1ABCXYZ",
    "title": "Quantum Computing Explained",
    "script": "Quantum computing is a rapidly-emerging technology...",
    "duration": 30.0,
    "aspect_ratio": "9:16",
    "style": "cinematic",
    "status": "DRAFT",
    "created_at": "2026-06-30T16:45:00.000Z",
    "updated_at": "2026-06-30T16:45:00.000Z"
  }
  ```
* **Error Response**: `422 Unprocessable Entity` (Validation failure)

---

### Start Video Generation
Queues a multi-stage execution workflow task in Celery to generate video assets.
* **Method**: `POST`
* **Path**: `/api/v1/generate`
* **Request Payload**:
  ```json
  {
    "project_id": "proj_01J1ABCXYZ"
  }
  ```
* **Success Response**: `202 Accepted`
  ```json
  {
    "job_id": "job_01J1JOBXYZ",
    "project_id": "proj_01J1ABCXYZ",
    "status": "PENDING",
    "created_at": "2026-06-30T16:46:02.123Z"
  }
  ```
* **Error Response**: `404 Not Found` (Project ID invalid)

---

### Get Job Status & Logs
Checks the status progress, logs, and potential error details of a generation job.
* **Method**: `GET`
* **Path**: `/api/v1/jobs/{id}`
* **Success Response**: `200 OK`
  ```json
  {
    "job_id": "job_01J1JOBXYZ",
    "project_id": "proj_01J1ABCXYZ",
    "status": "RUNNING",
    "progress_percent": 45,
    "error_message": null,
    "logs": [
      {
        "timestamp": "2026-06-30T16:46:10.000Z",
        "log_level": "INFO",
        "message": "Script division into 4 scenes completed."
      },
      {
        "timestamp": "2026-06-30T16:46:25.000Z",
        "log_level": "INFO",
        "message": "Generated scene 1 video (100% complete)."
      }
    ],
    "created_at": "2026-06-30T16:46:02.123Z"
  }
  ```

---

### List Projects
Retrieves a list of project workspaces belonging to the authenticated user.
* **Method**: `GET`
* **Path**: `/api/v1/projects`
* **Success Response**: `200 OK`
  ```json
  [
    {
      "id": "proj_01J1ABCXYZ",
      "title": "Quantum Computing Explained",
      "status": "RENDERED",
      "created_at": "2026-06-30T16:45:00.000Z"
    }
  ]
  ```

---

### Delete Project
Deletes a project and purge all associated files.
* **Method**: `DELETE`
* **Path**: `/api/v1/projects/{id}`
* **Success Response**: `204 No Content`

---

### Get Expiring Download Link
Generates a pre-signed storage link for downloading the final rendered video MP4.
* **Method**: `GET`
* **Path**: `/api/v1/download/{id}`
* **Success Response**: `200 OK`
  ```json
  {
    "project_id": "proj_01J1ABCXYZ",
    "download_url": "https://video-generation-assets.s3.amazonaws.com/outputs/proj_01J1ABCXYZ_final.mp4?AWSAccessKeyId=AKIAIOSFODNN7EXAMPLE&Signature=vjbyPxybdZaNmGa%2ByT272YEAiv4%3D&Expires=1700000000",
    "expires_at": "2026-06-30T17:46:00.000Z"
  }
  ```
* **Error Response**: `404 Not Found` or `400 Bad Request` (Video not rendered yet)
