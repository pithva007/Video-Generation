import pytest
from io import BytesIO
from unittest.mock import MagicMock, patch
from backend.app.providers.local_storage import LocalStorageProvider
from backend.app.providers.s3_storage import S3StorageProvider

@pytest.mark.asyncio
async def test_local_storage_provider_lifecycle(tmp_path):
    """Verifies complete upload, download, check, URL signature, and delete operations locally."""
    provider = LocalStorageProvider(base_directory=str(tmp_path))
    file_path = "test_env/job_123/research/image/demo.png"
    test_content = b"local_file_raw_data_bytes"
    data = BytesIO(test_content)

    # 1. Upload
    url = await provider.upload(file_path, data, "image/png")
    assert url is not None
    assert await provider.exists(file_path) is True

    # 2. Download
    downloaded_buffer = await provider.download(file_path)
    assert downloaded_buffer.getvalue() == test_content

    # 3. Generate Link
    presigned_url = await provider.generate_url(file_path)
    assert "demo.png" in presigned_url

    # 4. Delete
    await provider.delete(file_path)
    assert await provider.exists(file_path) is False


@pytest.mark.asyncio
@patch("boto3.client")
async def test_s3_storage_provider_lifecycle(mock_boto_client):
    """Verifies complete S3/MinIO Boto3 integration wrappers using mock responses."""
    mock_s3 = MagicMock()
    mock_boto_client.return_value = mock_s3
    
    # Setup head check mocks
    mock_s3.head_bucket.return_value = {}

    provider = S3StorageProvider(
        endpoint_url="localhost:9000",
        access_key="minio_user",
        secret_key="minio_secret_password",
        bucket_name="platform-bucket"
    )

    file_path = "test_env/job_456/planning/video/clip.mp4"
    test_content = b"s3_file_raw_data_bytes"
    data = BytesIO(test_content)

    # 1. Upload
    await provider.upload(file_path, data, "video/mp4")
    mock_s3.put_object.assert_called_with(
        Bucket="platform-bucket",
        Key=file_path,
        Body=test_content,
        ContentType="video/mp4"
    )

    # 2. Download
    mock_s3.get_object.return_value = {
        "Body": MagicMock(read=lambda: test_content)
    }
    downloaded_buffer = await provider.download(file_path)
    assert downloaded_buffer.getvalue() == test_content

    # 3. Check Existence
    mock_s3.head_object.return_value = {}
    assert await provider.exists(file_path) is True

    # 4. Generate URL Link
    mock_s3.generate_presigned_url.return_value = "https://presigned.s3.amazonaws.com/clip.mp4"
    url = await provider.generate_url(file_path, expiration_seconds=600)
    assert url == "https://presigned.s3.amazonaws.com/clip.mp4"
    mock_s3.generate_presigned_url.assert_called_with(
        ClientMethod="get_object",
        Params={"Bucket": "platform-bucket", "Key": file_path},
        ExpiresIn=600
    )

    # 5. Delete
    await provider.delete(file_path)
    mock_s3.delete_object.assert_called_with(
        Bucket="platform-bucket",
        Key=file_path
    )
