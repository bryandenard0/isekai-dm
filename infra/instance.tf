# The server, and the separate disk that holds the database (kept when the server is replaced).

data "aws_ssm_parameter" "al2023_arm" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64"
}

resource "aws_ebs_volume" "data" {
  availability_zone = aws_subnet.public.availability_zone
  size              = var.data_volume_gb
  type              = "gp3"
  encrypted         = true
  tags              = { Name = "${local.name}-data", Backup = local.name }
  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_instance" "bot" {
  ami                    = data.aws_ssm_parameter.al2023_arm.value
  instance_type          = var.instance_type
  subnet_id              = aws_subnet.public.id
  vpc_security_group_ids = [aws_security_group.bot.id]
  iam_instance_profile   = aws_iam_instance_profile.bot.name

  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required" # IMDSv2 only
    http_put_response_hop_limit = 2          # the bot's container is one hop further away
  }

  root_block_device {
    volume_type = "gp3"
    volume_size = 20
    encrypted   = true
  }

  maintenance_options {
    auto_recovery = "default"
  }

  user_data = templatefile("${path.module}/../deploy/user_data.sh", {
    region                = var.region
    ecr_repo              = aws_ecr_repository.bot.repository_url
    ssm_prefix            = var.ssm_prefix
    backup_url            = "s3://${aws_s3_bucket.backups.bucket}/nightly/"
    data_volume_id_nodash = replace(aws_ebs_volume.data.id, "-", "")
  })

  tags = { Name = local.name }

  lifecycle {
    ignore_changes = [ami] # a newer Amazon Linux image doesn't replace a running server
  }
}

resource "aws_volume_attachment" "data" {
  device_name                    = "/dev/sdf"
  volume_id                      = aws_ebs_volume.data.id
  instance_id                    = aws_instance.bot.id
  stop_instance_before_detaching = true
}
