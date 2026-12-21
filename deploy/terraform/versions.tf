terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 5.80" }
  }
  # État partagé et verrouillé (à créer une fois) :
  # backend "s3" {
  #   bucket         = "idf-transit-tfstate"
  #   key            = "prod/terraform.tfstate"
  #   region         = "eu-west-3"
  #   dynamodb_table = "idf-transit-tflock"
  #   encrypt        = true
  # }
}

provider "aws" {
  region = var.region
  default_tags { tags = { Projet = "idf-transit", Environnement = var.env, GereePar = "terraform" } }
}
