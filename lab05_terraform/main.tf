variable "bucket_name" {
  description = "Unique name of the S3 bucket in VK Cloud."
  type        = string
}

# Создание бакета
resource "aws_s3_bucket" "example-bucket" {
  bucket        = var.bucket_name
  force_destroy = true
  region        = "ru-msk"
}

# Создание объектов
resource "aws_s3_object" "object-one" {
  bucket = aws_s3_bucket.example-bucket.bucket
  key    = "object-one"
  source = "docs/readme.md"
  acl    = "private"
  etag   = filemd5("docs/readme.md")
}

resource "aws_s3_object" "object-two" {
  bucket      = aws_s3_bucket.example-bucket.bucket
  key         = "tmp/object-two"
  source      = "docs/notes.txt"
  acl         = "private"
  source_hash = filemd5("docs/notes.txt")
}
