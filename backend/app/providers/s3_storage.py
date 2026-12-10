import logging
from io import BytesIO
import boto3
from botocore.client import Config
from botocore.exceptions import ClientError
from backend.app.providers.storage import StorageProvider
from backend.app.exceptions.custom_exceptions import StorageError

logger = logging.getLogger(__name__)

class S3StorageProvider(StorageProvider):
    """S3StorageProvider fully implementing object storage using Boto3 APIs."""

    def __init__(
        self, 
        endpoint_url: str, 
        access_key: str, 
        secret_key: str, 
        bucket_name: str,
        secure: bool = False
    ):
        self.bucket_name = bucket_name
        self.endpoint_url = endpoint_url
        
        # Format connection endpoint cleanly
        formatted_endpoint = endpoint_url
        if endpoint_url and not endpoint_url.startswith("http"):
            scheme = "https" if secure else "http"
            formatted_endpoint = f"{scheme}://{endpoint_url}"

        # Initialize boto3 S3 client
        self.s3_client = boto3.client(
            "s3",
            endpoint_url=formatted_endpoint,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            config=Config(signature_version="s3v4"),
            use_ssl=secure
        )
        
        # Verify or instantiate target bucket on startup
        self._ensure_bucket_exists()

    def _ensure_bucket_exists(self) -> None:
        """Verifies target bucket presence, attempting instantiation if missing."""
        try:
            self.s3_client.head_bucket(Bucket=self.bucket_name)
        except ClientError as e:
            error_code = e.response.get("Error", {}).get("Code")
            if error_code == "404" or error_code == "NoSuchBucket":
                try:
                    logger.info(f"Bucket '{self.bucket_name}' not found. Creating bucket...")
                    self.s3_client.create_bucket(Bucket=self.bucket_name)
                except Exception as ce:
                    logger.warning(f"Could not automatically create bucket '{self.bucket_name}': {ce}")
            else:
                logger.warning(f"Failed bucket head check '{self.bucket_name}': {e}")

    async def upload(self, file_path: str, data: BytesIO, content_type: str) -> str:
        try:
            # Ensure buffer pointer is reset
            data.seek(0)
            self.s3_client.put_object(
                Bucket=self.bucket_name,
                Key=file_path,
                Body=data.getvalue(),
                ContentType=content_type
            )
            # Return the S3 object key (file_path) for database storage
            # The download method expects just the key, not a full URL
            return file_path
        except ClientError as e:
            raise StorageError(f"Failed uploading file to S3: {e}")

    async def download(self, file_path: str) -> BytesIO:
        try:
            response = self.s3_client.get_object(Bucket=self.bucket_name, Key=file_path)
            return BytesIO(response["Body"].read())
        except ClientError as e:
            raise StorageError(f"Failed downloading file from S3: {e}")

    async def delete(self, file_path: str) -> None:
        try:
            self.s3_client.delete_object(Bucket=self.bucket_name, Key=file_path)
        except ClientError as e:
            raise StorageError(f"Failed deleting S3 file: {e}")

    async def exists(self, file_path: str) -> bool:
        try:
            self.s3_client.head_object(Bucket=self.bucket_name, Key=file_path)
            return True
        except ClientError as e:
            error_code = e.response.get("Error", {}).get("Code")
            if error_code in ["404", "NoSuchKey"]:
                return False
            logger.warning(f"Error checking S3 file existence: {e}")
            return False

    async def generate_url(self, file_path: str, expiration_seconds: int = 3600) -> str:
        try:
            return self.s3_client.generate_presigned_url(
                ClientMethod="get_object",
                Params={"Bucket": self.bucket_name, "Key": file_path},
                ExpiresIn=expiration_seconds
            )
        except ClientError as e:
            raise StorageError(f"Failed generating presigned S3 url: {e}")
