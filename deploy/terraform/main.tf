locals {
  name = "idf-transit-${var.env}"
  azs  = ["${var.region}a", "${var.region}b", "${var.region}c"]
}

# --- Réseau : sous-réseaux privés pour les nœuds et les données, publics pour les load balancers ---
module "vpc" {
  source  = "terraform-aws-modules/vpc/aws"
  version = "~> 5.16"

  name            = local.name
  cidr            = "10.40.0.0/16"
  azs             = local.azs
  private_subnets = ["10.40.1.0/24", "10.40.2.0/24", "10.40.3.0/24"]
  public_subnets  = ["10.40.101.0/24", "10.40.102.0/24", "10.40.103.0/24"]

  enable_nat_gateway = true
  single_nat_gateway = true # une seule passerelle NAT : économie (à tripler pour la haute disponibilité)

  private_subnet_tags = { "kubernetes.io/role/internal-elb" = 1 }
  public_subnet_tags  = { "kubernetes.io/role/elb" = 1 }
}

# --- Kubernetes managé ---
module "eks" {
  source  = "terraform-aws-modules/eks/aws"
  version = "~> 20.31"

  cluster_name                   = local.name
  cluster_version                = var.cluster_version
  vpc_id                         = module.vpc.vpc_id
  subnet_ids                     = module.vpc.private_subnets
  cluster_endpoint_public_access = true

  enable_cluster_creator_admin_permissions = true

  eks_managed_node_groups = {
    general = {
      ami_type       = "AL2023_ARM_64_STANDARD"
      instance_types = var.node_instance_types
      min_size       = 2
      max_size       = 6
      desired_size   = 3
    }
  }
}

# --- Lac de données (archives Parquet) et artefacts MLflow ---
resource "aws_s3_bucket" "lake" {
  bucket_prefix = "${local.name}-lake-"
}

resource "aws_s3_bucket" "mlflow" {
  bucket_prefix = "${local.name}-mlflow-"
}

resource "aws_s3_bucket_public_access_block" "private" {
  for_each                = { lake = aws_s3_bucket.lake.id, mlflow = aws_s3_bucket.mlflow.id }
  bucket                  = each.value
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "sse" {
  for_each = { lake = aws_s3_bucket.lake.id, mlflow = aws_s3_bucket.mlflow.id }
  bucket   = each.value
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "aws:kms" }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "lake" {
  bucket = aws_s3_bucket.lake.id
  rule {
    id     = "archives-froides"
    status = "Enabled"
    filter { prefix = "passages/" }
    transition {
      days          = 90
      storage_class = "GLACIER_IR" # archives de plus de 3 mois : stockage moins cher
    }
  }
}

# --- Données managées : Kafka (MSK), Redis (ElastiCache) ---
resource "aws_security_group" "data" {
  name_prefix = "${local.name}-data-"
  vpc_id      = module.vpc.vpc_id
  description = "Acces aux donnees depuis les noeuds EKS uniquement"

  ingress {
    description     = "Kafka TLS, Redis TLS"
    from_port       = 6379
    to_port         = 9094
    protocol        = "tcp"
    security_groups = [module.eks.node_security_group_id]
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_msk_cluster" "kafka" {
  cluster_name           = local.name
  kafka_version          = "3.8.x"
  number_of_broker_nodes = 3

  broker_node_group_info {
    instance_type   = "kafka.t3.small"
    client_subnets  = module.vpc.private_subnets
    security_groups = [aws_security_group.data.id]
    storage_info {
      ebs_storage_info { volume_size = 50 }
    }
  }

  encryption_info {
    encryption_in_transit {
      client_broker = "TLS" # chiffrement entre services et brokers (constat 7 de l'audit)
      in_cluster    = true
    }
  }
}

resource "aws_elasticache_subnet_group" "redis" {
  name       = local.name
  subnet_ids = module.vpc.private_subnets
}

resource "aws_elasticache_replication_group" "redis" {
  replication_group_id       = local.name
  description                = "Cache API et pub/sub temps reel"
  engine                     = "redis"
  engine_version             = "7.1"
  node_type                  = "cache.t4g.small"
  num_cache_clusters         = 2
  automatic_failover_enabled = true
  transit_encryption_enabled = true
  at_rest_encryption_enabled = true
  subnet_group_name          = aws_elasticache_subnet_group.redis.name
  security_group_ids         = [aws_security_group.data.id]
}

# --- Secrets (valeurs saisies hors Terraform : console AWS ou CI) ---
resource "aws_secretsmanager_secret" "platform" {
  name_prefix = "${local.name}/platform-"
  description = "Secrets applicatifs (JWT, mots de passe, cles OAuth) synchronises vers Kubernetes"
}
