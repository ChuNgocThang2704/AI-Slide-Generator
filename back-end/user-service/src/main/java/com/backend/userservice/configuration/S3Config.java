package com.backend.userservice.configuration;

import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import software.amazon.awssdk.auth.credentials.AwsBasicCredentials;
import software.amazon.awssdk.auth.credentials.StaticCredentialsProvider;
import software.amazon.awssdk.regions.Region;
import software.amazon.awssdk.services.s3.S3Client;
import software.amazon.awssdk.services.s3.S3Configuration;
import software.amazon.awssdk.services.s3.model.CreateBucketRequest;
import software.amazon.awssdk.services.s3.model.HeadBucketRequest;

import java.net.URI;

/**
 * AWS S3 by default. With aws.s3.endpoint set, the same SDK talks to a self-hosted S3-compatible
 * store (SeaweedFS on the server) using path-style addresses, and the bucket is created on start.
 */
@Configuration
@Slf4j
public class S3Config {

    @Value("${aws.access-key}")
    private String accessKey;

    @Value("${aws.secret-key}")
    private String secretKey;

    @Value("${aws.region}")
    private String region;

    @Value("${aws.s3.bucket:}")
    private String bucket;

    @Value("${aws.s3.endpoint:}")
    private String endpoint;

    @Value("${aws.s3.public-endpoint:}")
    private String publicEndpoint;

    private StaticCredentialsProvider credentials() {
        return StaticCredentialsProvider.create(AwsBasicCredentials.create(accessKey, secretKey));
    }

    @Bean
    public S3Client s3Client() {
        var builder = S3Client.builder()
                .region(Region.of(region))
                .credentialsProvider(credentials());
        if (endpoint.isBlank()) {
            return builder.build();
        }
        S3Client client = builder.endpointOverride(URI.create(endpoint))
                .forcePathStyle(true)
                .build();
        ensureBucket(client);
        return client;
    }

    private void ensureBucket(S3Client client) {
        if (bucket.isBlank()) return;
        try {
            client.headBucket(HeadBucketRequest.builder().bucket(bucket).build());
        } catch (Exception missing) {
            try {
                client.createBucket(CreateBucketRequest.builder().bucket(bucket).build());
                log.info("Created bucket {} at {}", bucket, endpoint);
            } catch (Exception exception) {
                // Another service may have created it at the same moment; uploads report any real problem.
                log.warn("Could not create bucket {}: {}", bucket, exception.getMessage());
            }
        }
    }
}
